# Implementation Plan

## 1. Project setup

- Create `app.py` as the complete application.
- Create `launch.bat` with a uv setup flow that prompts before installing uv or creating the project environment.
- Create `pyproject.toml` for the application dependencies and uv environment.
- Create a minimal `README.md` with launch instructions.
- Put implementation planning and execution documents in `docs/`.

## 2. Dependencies

- Use the latest compatible versions of Python packages.
- Core dependencies: `httpx`, `beautifulsoup4`, `Pillow`.
- Add the smallest available Cloudflare challenge-handling dependency or integration if required; keep it isolated behind the HTTP client setup.
- Do not add a database, framework, or separate application modules.

## 3. Tkinter interface

- Build a single-window Tkinter UI in `app.py`.
- Add controls for:
  - Start URL.
  - Target folder browse button.
  - Minimum width and height fields, defaulting to `800`.
  - Crawl depth field, defaulting to `3`; depth `1` means the start page only.
  - Cross-domain checkbox, enabled by default.
  - Optional plain-text link filter.
  - Download, Stop, Open folder, and Convert to PNG buttons.
- Keep Download and Stop state consistent with worker activity.
- Grey Convert to PNG when no unconverted or non-PNG images remain.
- Reserve a status line for the current page, errors, and final summary.
- Add a thumbnail grid for supported images in the selected folder.
- Double-clicking a thumbnail or its filename opens the image in the default Windows image app; if the file is gone, report it in the status line and refresh the grid.
- The mouse wheel scrolls the thumbnail grid while the pointer is over the thumbnail area; elsewhere it keeps its normal behavior.

## 4. Worker and UI communication

- Run crawling and PNG conversion on background threads.
- Use one queue to send status, progress, saved-image, prompt, and completion events to the UI thread.
- Process queue events with Tkinter's UI thread timer.
- Stop crawling after the current download completes.
- Present Replace, Skip, Skip all, and delete-original prompts on the UI thread.
- Block the worker only while it waits for the user's prompt answer.

## 5. HTTP and crawling

- Create a shared `httpx` client with browser-like headers, redirects, timeout, and retry settings.
- Stream page responses and discard non-HTML responses without reading large bodies.
- Parse only HTML responses with BeautifulSoup.
- Normalize relative URLs and remove fragments.
- Crawl breadth-first to the configured depth.
- Track visited URLs to prevent loops.
- Use the link filter as a case-insensitive plain substring match.
- Apply the cross-domain setting consistently to both followed links and downloaded images.
- Keep page and image host checks based on the start URL's domain.
- Do not follow images behind login-only pages or download `srcset`, SVG, CSS backgrounds, or `data-src` images.
- Include Cloudflare challenge handling so protected image pages do not stop the crawl.

## 6. Image handling

- Inspect linked page images with Pillow after downloading into memory or a temporary response stream.
- Download only images meeting both minimum width and height.
- Exclude SVG and unsupported image formats.
- Use the HTTP response filename or URL filename as the target name.
- Add duplicate-name handling:
  - Replace overwrites the existing file.
  - Skip leaves it unchanged.
  - Skip all leaves every later duplicate unchanged.
- Refresh thumbnails after newly saved images and after crawl completion.
- Use Pillow to generate thumbnail previews without expanding the main window layout unnecessarily.

## 7. PNG conversion

- Identify conversion candidates as image files that are not already `.png`.
- Consider an existing PNG with the same base name an already-covered target and skip conversion.
- Run conversion in the background thread.
- Preserve the target folder's existing filename for the source and write the base-name `.png` beside it.
- Stop ends the conversion after the current image; images already converted are kept.
- Refresh the thumbnail view once after conversion, loading thumbnails one at a time so the UI stays responsive.
- Ask once after conversion whether to delete original source images.
- Delete only successfully converted originals.
- Update the Convert button state after refresh.

## 8. Folder operations

- Use Tkinter folder selection for the target folder.
- Open the selected folder in Windows Explorer.
- Refresh thumbnails when a folder is selected or changed.
- Surface folder, network, and conversion errors in the status line.

## 9. Status and error handling

- Show the current page while crawling and report image download outcomes.
- Report skipped undersized and duplicate images.
- End each operation with an aggregate summary: pages visited, images downloaded, skipped, and failed.
- Keep the UI responsive and continue to the next item after recoverable page or image failures.

## 10. Verification

- Test depth `1` so only the start page is crawled.
- Test depth values, cross-domain enabled and disabled, and plain-text link filtering.
- Test duplicate Replace, Skip, and Skip all behavior.
- Test undersized, SVG, CSS background, and `data-src` exclusions.
- Test streaming behavior against an HTML page and a large non-HTML response.
- Test PNG conversion, same-name PNG handling, delete-original confirmation, and thumbnail refresh.
- Test Stop while an active download is in progress.
- Test launch and environment setup with uv on Windows.
