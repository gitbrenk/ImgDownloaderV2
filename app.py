import io
import os
import queue
import re
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from urllib.parse import unquote, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from PIL import Image, ImageTk

try:
    from curl_cffi import requests as curl_requests
except ImportError:
    curl_requests = None


SUPPORTED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff"}
IMAGE_MIME_TYPES = {"image/jpeg", "image/png", "image/gif", "image/bmp", "image/webp", "image/tiff"}


def is_cloudflare_challenge(text):
    sample = text.lower()
    return (
        "cf-chl-" in sample
        or "checking your browser" in sample
        or "attention required! | cloudflare" in sample
        or "just a moment..." in sample
    )


def fetch_with_curl(url):
    if curl_requests is None:
        return None
    try:
        response = curl_requests.get(
            url,
            impersonate="chrome",
            allow_redirects=True,
            timeout=30,
        )
        if response.status_code >= 400:
            return None
        return response.text
    except Exception:
        return None


def fetch_image_with_curl(url):
    if curl_requests is None:
        return None, None
    try:
        response = curl_requests.get(
            url,
            impersonate="chrome",
            allow_redirects=True,
            timeout=30,
        )
        if response.status_code >= 400:
            return None, None
        content_type = response.headers.get("content-type", "").lower().split(";", 1)[0]
        return response.content, content_type
    except Exception:
        return None, None


def image_filename(url, headers, content_type):
    disposition = headers.get("content-disposition", "")
    match = re.search(r'filename="?([^";]+)', disposition, re.I)
    if match:
        filename = unquote(match.group(1).strip())
    else:
        filename = unquote(os.path.basename(urlparse(url).path))

    if not filename:
        filename = "image"

    filename = re.sub(r'[<>:"/\\|?*\x00-\x1F]', "_", filename).strip()
    if not filename:
        filename = "image"

    extension = os.path.splitext(filename)[1].lower()
    mime_extensions = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/gif": ".gif",
        "image/bmp": ".bmp",
        "image/webp": ".webp",
        "image/tiff": ".tiff",
    }
    if extension not in SUPPORTED_IMAGE_EXTENSIONS:
        filename += mime_extensions.get(content_type, "")
    return filename


def conversion_candidates(folder):
    if not folder or not os.path.isdir(folder):
        return []
    candidates = []
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        stem, extension = os.path.splitext(name)
        extension = extension.lower()
        if extension == ".png" or extension not in SUPPORTED_IMAGE_EXTENSIONS:
            continue
        if os.path.exists(os.path.join(folder, stem + ".png")):
            continue
        candidates.append(path)
    return candidates


class ImageDownloaderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Image Downloader")
        self.root.geometry("980x760")
        self.root.minsize(720, 560)

        self.events = queue.Queue()
        self.stop_requested = threading.Event()
        self.worker_active = False
        self.skip_all_duplicates = False
        self.thumbnail_refs = []
        self.thumbnail_paths = set()
        self.pending_thumbnails = []
        self.thumbnail_job = None
        self.stop_message = ""
        self.skipped_urls = []

        self.url_var = tk.StringVar()
        self.folder_var = tk.StringVar()
        self.width_var = tk.StringVar(value="800")
        self.height_var = tk.StringVar(value="800")
        self.depth_var = tk.StringVar(value="3")
        self.cross_domain_var = tk.BooleanVar(value=True)
        self.link_filter_var = tk.StringVar()

        self.build_ui()
        self.refresh_thumbnails()
        self.poll_events()

    def build_ui(self):
        controls = ttk.Frame(self.root, padding=10)
        controls.pack(fill="x")

        ttk.Label(controls, text="Start URL").grid(row=0, column=0, sticky="w")
        ttk.Entry(controls, textvariable=self.url_var).grid(
            row=0, column=1, columnspan=5, sticky="ew", padx=(8, 0)
        )

        ttk.Label(controls, text="Target folder").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(controls, textvariable=self.folder_var).grid(
            row=1, column=1, columnspan=4, sticky="ew", padx=(8, 0), pady=(8, 0)
        )
        ttk.Button(controls, text="Browse", command=self.choose_folder).grid(
            row=1, column=5, padx=(8, 0), pady=(8, 0)
        )

        ttk.Label(controls, text="Minimum width").grid(row=2, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(controls, textvariable=self.width_var, width=10).grid(
            row=2, column=1, sticky="w", padx=(8, 0), pady=(8, 0)
        )
        ttk.Label(controls, text="Minimum height").grid(row=2, column=2, sticky="w", pady=(8, 0))
        ttk.Entry(controls, textvariable=self.height_var, width=10).grid(
            row=2, column=3, sticky="w", padx=(8, 0), pady=(8, 0)
        )
        ttk.Label(controls, text="Crawl depth").grid(row=2, column=4, sticky="w", pady=(8, 0))
        ttk.Entry(controls, textvariable=self.depth_var, width=10).grid(
            row=2, column=5, sticky="w", padx=(8, 0), pady=(8, 0)
        )

        ttk.Checkbutton(
            controls,
            text="Allow cross-domain URLs",
            variable=self.cross_domain_var,
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(controls, text="Only follow links containing").grid(
            row=3, column=2, columnspan=2, sticky="w", pady=(8, 0)
        )
        ttk.Entry(controls, textvariable=self.link_filter_var).grid(
            row=3, column=4, columnspan=2, sticky="ew", pady=(8, 0)
        )

        controls.columnconfigure(1, weight=1)
        controls.columnconfigure(3, weight=1)
        controls.columnconfigure(5, weight=1)

        buttons = ttk.Frame(self.root, padding=(10, 0, 10, 8))
        buttons.pack(fill="x")
        self.download_button = ttk.Button(buttons, text="Download", command=self.start_download)
        self.download_button.pack(side="left")
        self.stop_button = ttk.Button(buttons, text="Stop", command=self.stop_download, state="disabled")
        self.stop_button.pack(side="left", padx=(8, 0))
        ttk.Button(buttons, text="Open folder", command=self.open_folder).pack(side="left", padx=(8, 0))
        self.convert_button = ttk.Button(buttons, text="Convert to PNG", command=self.start_conversion)
        self.convert_button.pack(side="left", padx=(8, 0))
        self.update_convert_button()

        separator = ttk.Separator(self.root)
        separator.pack(fill="x", padx=10)

        self.gallery_frame = ttk.Frame(self.root, padding=10)
        self.gallery_frame.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(self.gallery_frame, background="#f2f2f2", highlightthickness=0)
        scrollbar = ttk.Scrollbar(self.gallery_frame, orient="vertical", command=self.canvas.yview)
        self.thumbnail_grid = ttk.Frame(self.canvas)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.canvas.create_window((0, 0), window=self.thumbnail_grid, anchor="nw")
        self.thumbnail_grid.bind(
            "<Configure>",
            lambda event: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        self.root.bind_all("<MouseWheel>", self.scroll_thumbnails)

        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(self.root, textvariable=self.status_var, anchor="w", padding=(10, 6)).pack(
            fill="x"
        )

        skipped_frame = ttk.LabelFrame(self.root, text="Skipped URLs", padding=(8, 4, 8, 8))
        skipped_frame.pack(fill="x", padx=10, pady=(0, 10))
        skipped_toolbar = ttk.Frame(skipped_frame)
        skipped_toolbar.pack(fill="x")
        ttk.Button(skipped_toolbar, text="Clear", command=self.clear_skipped_urls).pack(side="right")

        skipped_body = ttk.Frame(skipped_frame)
        skipped_body.pack(fill="x")
        self.skipped_text = tk.Text(
            skipped_body,
            height=5,
            wrap="none",
            state="disabled",
            background="#f9f9f9",
        )
        skipped_scrollbar = ttk.Scrollbar(
            skipped_body,
            orient="vertical",
            command=self.skipped_text.yview,
        )
        self.skipped_text.configure(yscrollcommand=skipped_scrollbar.set)
        self.skipped_text.pack(side="left", fill="both", expand=True)
        skipped_scrollbar.pack(side="right", fill="y")

    def scroll_thumbnails(self, event):
        widget = self.root.winfo_containing(event.x_root, event.y_root)
        gallery = str(self.gallery_frame)
        if widget and (str(widget) == gallery or str(widget).startswith(gallery + ".")):
            self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def choose_folder(self):
        folder = filedialog.askdirectory(initialdir=self.folder_var.get() or None)
        if folder:
            self.folder_var.set(folder)
            self.refresh_thumbnails()
            self.update_convert_button()

    def open_folder(self):
        folder = self.folder_var.get().strip()
        if not folder:
            messagebox.showwarning("Open folder", "Select a target folder first.")
            return
        if not os.path.isdir(folder):
            messagebox.showwarning("Open folder", "The target folder does not exist.")
            return
        os.startfile(folder)

    def start_download(self):
        if self.worker_active:
            return
        self.clear_skipped_urls()
        start_url = self.url_var.get().strip()
        folder = self.folder_var.get().strip()
        if not start_url:
            messagebox.showwarning("Download", "Enter a start URL.")
            return
        if not folder:
            messagebox.showwarning("Download", "Select a target folder.")
            return
        if not os.path.isdir(folder):
            messagebox.showwarning("Download", "The target folder does not exist.")
            return
        try:
            parsed = urlparse(start_url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                raise ValueError
            min_width = int(self.width_var.get())
            min_height = int(self.height_var.get())
            depth = int(self.depth_var.get())
            if min_width < 1 or min_height < 1 or depth < 1:
                raise ValueError
        except ValueError:
            messagebox.showwarning(
                "Download",
                "Enter a valid URL and positive numeric values for size and depth.",
            )
            return

        self.worker_active = True
        self.stop_requested.clear()
        self.skip_all_duplicates = False
        self.download_button.config(state="disabled")
        self.stop_button.config(state="normal")
        self.stop_message = "Stopping after the current download..."
        self.status_var.set("Starting crawl...")
        options = {
            "start_url": start_url,
            "folder": folder,
            "min_width": min_width,
            "min_height": min_height,
            "depth": depth,
            "cross_domain": self.cross_domain_var.get(),
            "link_filter": self.link_filter_var.get(),
        }
        threading.Thread(target=self.download_worker, args=(options,), daemon=True).start()

    def stop_download(self):
        if self.worker_active:
            self.stop_requested.set()
            self.stop_button.config(state="disabled")
            self.status_var.set(self.stop_message)

    def download_worker(self, options):
        summary = {
            "pages": 0,
            "downloaded": 0,
            "skipped": 0,
            "failed": 0,
        }

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,image/avif,image/webp,*/*",
            "Accept-Language": "en-US,en;q=0.9",
        }

        try:
            client = httpx.Client(
                headers=headers,
                follow_redirects=True,
                timeout=httpx.Timeout(30.0),
            )
        except Exception as exc:
            self.events.put(("complete", f"Could not create HTTP client: {exc}", summary))
            return

        start_host = urlparse(options["start_url"]).hostname.lower()
        visited = set()
        queue_items = [(options["start_url"], 1)]

        try:
            while queue_items and not self.stop_requested.is_set():
                url, depth = queue_items.pop(0)
                normalized_url = url.split("#", 1)[0]
                if normalized_url in visited:
                    continue
                visited.add(normalized_url)

                self.events.put(("status", f"Crawling {normalized_url}"))
                html = self.fetch_html(client, normalized_url)
                if html is None:
                    summary["failed"] += 1
                    continue
                summary["pages"] += 1

                soup = BeautifulSoup(html, "html.parser")
                image_urls = []
                link_urls = []

                for img in soup.find_all("img"):
                    src = img.get("src")
                    if not src:
                        lazy_src = img.get("data-src")
                        if lazy_src:
                            absolute = urljoin(normalized_url, lazy_src.strip())
                            self.events.put(("skip", absolute, "Lazy-loaded data-src image"))
                        continue
                    src = src.strip()
                    if src.lower().startswith("data:"):
                        self.events.put(("skip", src, "Data URL image"))
                        continue
                    if urlparse(src).path.lower().endswith(".svg"):
                        absolute = urljoin(normalized_url, src)
                        self.events.put(("skip", absolute, "SVG image"))
                        continue
                    absolute = urljoin(normalized_url, src)
                    if self.allowed_url(absolute, start_host, options["cross_domain"]):
                        image_urls.append(absolute)
                    else:
                        self.events.put(("skip", absolute, "Cross-domain image"))

                if depth < options["depth"]:
                    link_filter = options["link_filter"].lower()
                    for anchor in soup.find_all("a", href=True):
                        absolute = urljoin(normalized_url, anchor["href"])
                        absolute = absolute.split("#", 1)[0]
                        if not absolute.startswith(("http://", "https://")):
                            continue
                        if link_filter and link_filter not in absolute.lower():
                            self.events.put(("skip", absolute, "Link does not match the text filter"))
                            continue
                        if self.allowed_url(absolute, start_host, options["cross_domain"]):
                            link_urls.append(absolute)
                        else:
                            self.events.put(("skip", absolute, "Cross-domain link"))

                for image_url in image_urls:
                    if self.stop_requested.is_set():
                        break
                    outcome = self.download_one_image(
                        client,
                        image_url,
                        options["folder"],
                        options["min_width"],
                        options["min_height"],
                    )
                    if outcome == "downloaded":
                        summary["downloaded"] += 1
                    elif outcome == "skipped":
                        summary["skipped"] += 1
                    else:
                        summary["failed"] += 1

                if self.stop_requested.is_set():
                    break
                for link_url in link_urls:
                    if link_url not in visited and link_url not in [
                        item[0].split("#", 1)[0] for item in queue_items
                    ]:
                        queue_items.append((link_url, depth + 1))
        finally:
            client.close()

        if self.stop_requested.is_set():
            final = "Stopped after the current download."
        else:
            final = "Download complete."
        self.events.put(("complete", final, summary))

    def allowed_url(self, url, start_host, cross_domain):
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        if cross_domain:
            return True
        return parsed.hostname.lower() == start_host

    def fetch_html(self, client, url):
        try:
            with client.stream("GET", url) as response:
                response.raise_for_status()
                content_type = response.headers.get("content-type", "").lower()
                if "text/html" not in content_type:
                    self.events.put(("skip", url, "Not an HTML page"))
                    return None
                body = response.read()
            text = body.decode(response.encoding or "utf-8", errors="replace")
            if is_cloudflare_challenge(text):
                fallback = fetch_with_curl(url)
                if fallback is not None and not is_cloudflare_challenge(fallback):
                    return fallback
                self.events.put(("skip", url, "Cloudflare challenge could not be bypassed"))
                return None
            return text
        except httpx.HTTPError as exc:
            self.events.put(("status", f"Page error: {url} - {exc}"))
            self.events.put(("skip", url, f"Page fetch error: {exc}"))
            return None

    def download_one_image(self, client, url, folder, min_width, min_height):
        try:
            response = client.get(url)
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").lower().split(";", 1)[0]
            data = response.content
            if content_type.startswith("text/html") or response.status_code == 403:
                fallback_data, fallback_type = fetch_image_with_curl(url)
                if fallback_data is not None:
                    data = fallback_data
                    content_type = fallback_type or content_type
            if content_type == "image/svg+xml" or content_type not in IMAGE_MIME_TYPES:
                self.events.put(("skip", url, "Unsupported image format"))
                return "skipped"

            with Image.open(io.BytesIO(data)) as image:
                image.load()
                width, height = image.size
                if width < min_width or height < min_height:
                    self.events.put(("status", f"Skipped undersized image: {url}"))
                    self.events.put(
                        (
                            "skip",
                            url,
                            f"Image is {width} x {height}; minimum is {min_width} x {min_height}",
                        )
                    )
                    return "skipped"

            filename = image_filename(url, response.headers, content_type)
            if not filename:
                return "skipped"
            target = os.path.join(folder, filename)

            if os.path.exists(target) and self.skip_all_duplicates:
                self.events.put(("skip", url, "Duplicate filename; Skip all remains selected"))
                return "skipped"

            if os.path.exists(target):
                answer_event = threading.Event()
                answer = {"value": "skip"}
                self.events.put(
                    (
                        "prompt_duplicate",
                        target,
                        answer,
                        answer_event,
                    )
                )
                answer_event.wait()
                decision = answer["value"]
                if decision == "replace":
                    pass
                elif decision == "skip_all":
                    self.skip_all_duplicates = True
                    self.events.put(("skip", url, "Duplicate filename; Skip all selected"))
                    return "skipped"
                else:
                    self.events.put(("skip", url, "Duplicate filename; Skip selected"))
                    return "skipped"

            with open(target, "wb") as image_file:
                image_file.write(data)
            self.events.put(("status", f"Saved {filename}"))
            self.events.put(("saved", target))
            return "downloaded"
        except (httpx.HTTPError, OSError, Image.UnidentifiedImageError, Image.DecompressionBombError) as exc:
            self.events.put(("status", f"Image error: {url} - {exc}"))
            return "failed"

    def start_conversion(self):
        folder = self.folder_var.get().strip()
        if not folder or not os.path.isdir(folder) or self.worker_active:
            return
        candidates = conversion_candidates(folder)
        if not candidates:
            return

        self.worker_active = True
        self.stop_requested.clear()
        self.download_button.config(state="disabled")
        self.stop_button.config(state="normal")
        self.update_convert_button()
        self.stop_message = "Stopping after the current image..."
        self.status_var.set("Converting images...")
        threading.Thread(target=self.conversion_worker, args=(folder, candidates), daemon=True).start()

    def conversion_worker(self, folder, candidates):
        converted = []
        failed = 0
        for source in candidates:
            if self.stop_requested.is_set():
                break
            try:
                output = os.path.join(folder, os.path.splitext(os.path.basename(source))[0] + ".png")
                with Image.open(source) as image:
                    if "A" in image.getbands():
                        image = image.convert("RGBA")
                    else:
                        image = image.convert("RGB")
                    image.save(output, "PNG")
                converted.append(source)
                self.events.put(("status", f"Converted {os.path.basename(source)}"))
            except (OSError, Image.UnidentifiedImageError, Image.DecompressionBombError) as exc:
                failed += 1
                self.events.put(("status", f"Convert error: {os.path.basename(source)} - {exc}"))

        if converted:
            self.events.put(("prompt_delete", converted))
        summary = {"converted": len(converted), "failed": failed}
        if self.stop_requested.is_set():
            final = "PNG conversion stopped."
        else:
            final = "PNG conversion complete."
        self.events.put(("conversion_complete", final, summary))

    def poll_events(self):
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind == "status":
                    self.status_var.set(event[1])
                elif kind == "skip":
                    self.add_skipped_url(event[1], event[2])
                elif kind == "saved":
                    self.add_thumbnail(event[1])
                elif kind == "prompt_duplicate":
                    self.prompt_duplicate(event[1], event[2], event[3])
                elif kind == "prompt_delete":
                    self.prompt_delete_originals(event[1])
                elif kind == "complete":
                    summary = event[2]
                    self.status_var.set(
                        f"{event[1]} Pages: {summary['pages']}; "
                        f"downloaded: {summary['downloaded']}; "
                        f"skipped: {summary['skipped']}; failed: {summary['failed']}"
                    )
                    self.worker_active = False
                    self.download_button.config(state="normal")
                    self.stop_button.config(state="disabled")
                    self.refresh_thumbnails()
                    self.update_convert_button()
                elif kind == "conversion_complete":
                    summary = event[2]
                    self.status_var.set(
                        f"{event[1]} Converted: {summary['converted']}; "
                        f"failed: {summary['failed']}"
                    )
                    self.worker_active = False
                    self.download_button.config(state="normal")
                    self.stop_button.config(state="disabled")
                    self.refresh_thumbnails()
                    self.update_convert_button()
        except queue.Empty:
            pass
        self.root.after(100, self.poll_events)

    def prompt_duplicate(self, target, answer, answer_event):
        dialog = tk.Toplevel(self.root)
        dialog.title("Image already exists")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.resizable(False, False)
        ttk.Label(
            dialog,
            text=f"{os.path.basename(target)} already exists.",
            padding=12,
        ).grid(row=0, column=0, columnspan=3)

        def choose(value):
            answer["value"] = value
            dialog.destroy()
            answer_event.set()

        ttk.Button(dialog, text="Replace", command=lambda: choose("replace")).grid(
            row=1, column=0, padx=8, pady=(0, 12)
        )
        ttk.Button(dialog, text="Skip", command=lambda: choose("skip")).grid(
            row=1, column=1, padx=8, pady=(0, 12)
        )
        ttk.Button(dialog, text="Skip all", command=lambda: choose("skip_all")).grid(
            row=1, column=2, padx=8, pady=(0, 12)
        )
        dialog.protocol("WM_DELETE_WINDOW", lambda: choose("skip"))

    def prompt_delete_originals(self, originals):
        if not messagebox.askyesno(
            "Delete originals",
            f"Delete {len(originals)} original image file(s) after conversion?",
        ):
            return
        for source in originals:
            try:
                os.remove(source)
            except OSError as exc:
                self.events.put(("status", f"Could not delete {os.path.basename(source)}: {exc}"))

    def add_skipped_url(self, url, reason):
        entry = f"{url}\t{reason}"
        if entry in self.skipped_urls:
            return
        self.skipped_urls.append(entry)
        self.skipped_text.config(state="normal")
        self.skipped_text.insert("end", entry + "\n")
        self.skipped_text.see("end")
        self.skipped_text.config(state="disabled")

    def clear_skipped_urls(self):
        self.skipped_urls = []
        self.skipped_text.config(state="normal")
        self.skipped_text.delete("1.0", "end")
        self.skipped_text.config(state="disabled")

    def refresh_thumbnails(self):
        if self.thumbnail_job:
            self.root.after_cancel(self.thumbnail_job)
            self.thumbnail_job = None
        for widget in self.thumbnail_grid.winfo_children():
            widget.destroy()
        self.thumbnail_refs.clear()
        self.thumbnail_paths.clear()
        folder = self.folder_var.get().strip()
        if not folder or not os.path.isdir(folder):
            ttk.Label(self.thumbnail_grid, text="Select a target folder to view images.").grid(
                row=0, column=0, padx=10, pady=10
            )
            return

        files = []
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            if os.path.isfile(path) and os.path.splitext(name)[1].lower() in SUPPORTED_IMAGE_EXTENSIONS:
                files.append(path)
        files.sort(key=lambda path: os.path.basename(path).lower())

        if not files:
            ttk.Label(self.thumbnail_grid, text="No images in this folder.").grid(
                row=0, column=0, padx=10, pady=10
            )
            return

        self.pending_thumbnails = files
        self.load_next_thumbnail()

    def load_next_thumbnail(self):
        # One image per timer tick, so decoding a large folder does not freeze the UI.
        self.add_thumbnail(self.pending_thumbnails.pop(0))
        if self.pending_thumbnails:
            self.thumbnail_job = self.root.after(10, self.load_next_thumbnail)
        else:
            self.thumbnail_job = None

    def add_thumbnail(self, path):
        if path in self.thumbnail_paths:
            return
        if not self.thumbnail_paths:
            for widget in self.thumbnail_grid.winfo_children():
                widget.destroy()
        try:
            with Image.open(path) as image:
                image.thumbnail((150, 150))
                photo = ImageTk.PhotoImage(image.copy())
        except (OSError, Image.UnidentifiedImageError, Image.DecompressionBombError):
            return
        columns = 5
        index = len(self.thumbnail_refs)
        self.thumbnail_refs.append(photo)
        self.thumbnail_paths.add(path)
        cell = ttk.Frame(self.thumbnail_grid, padding=6)
        cell.grid(row=index // columns, column=index % columns, sticky="n")
        image_label = ttk.Label(cell, image=photo)
        image_label.pack()
        name = os.path.basename(path)
        if len(name) > 22:
            name = name[:19] + "..."
        name_label = ttk.Label(cell, text=name)
        name_label.pack()
        for label in (image_label, name_label):
            label.bind("<Double-Button-1>", lambda event: self.open_image(path))

    def open_image(self, path):
        if not os.path.isfile(path):
            self.status_var.set(f"Image no longer exists: {os.path.basename(path)}")
            self.refresh_thumbnails()
            self.update_convert_button()
            return
        os.startfile(path)

    def update_convert_button(self):
        folder = self.folder_var.get().strip()
        candidates = conversion_candidates(folder) if folder and os.path.isdir(folder) else []
        if candidates and not self.worker_active:
            self.convert_button.config(state="normal")
        else:
            self.convert_button.config(state="disabled")


def main():
    root = tk.Tk()
    app = ImageDownloaderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
