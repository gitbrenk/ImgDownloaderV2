# The Image Downloader app

## Business Requirements

This project is building an Image Downloader Windows 11 App. Key features:
- Has a text field to enter a URL containing images
- Has the ability for the user to browse and select a folder storing images downloaded
- Has the ability for the user to select the minimum size (width and height in pixels) of the images to download, 800 x 800 by default. Images below the minimum size will not be downloaded eg. thumbnails, ads
- When downloading images the app will crawl 3 levels deep by default, but the user can specify how many levels deep to crawl. Depth 1 is the start page only
- The app will allow user to specify whether to download from cross-domain URLs. This applies to both followed links and images. Enabled by default
- Has an optional "Only follow links containing" text field. When set, only links containing that text are followed (e.g. a gallery id, to keep the crawl inside one multi-page gallery whose images are on another domain)
- If an image with the same name already exists in the target folder, prompts the user to Replace, Skip or Skip all
- Has Download and Stop buttons. Stop ends the crawl after the current download, or a PNG conversion after the current image
- Has an "Open folder" button that opens the target folder in Explorer
- Has a "Convert to PNG" button that converts all images in the target folder to .png in the same folder, then asks whether to delete the original images. It is greyed out when every image in the folder is already PNG (or already has a PNG with the same name)
- When a folder is selected, shows thumbnails of the images already in it. Newly downloaded images are added as they are saved, and the view refreshes when a crawl or PNG conversion finishes
- Double-clicking a thumbnail opens the image in the default Windows image viewer
- The mouse wheel scrolls the thumbnails when the pointer is over them
- Shows a status line with the current page, errors and a final summary

## Limitations

- SVG images, CSS background images and lazy-loaded `data-src` images are not downloaded
- No login support: images only available to logged-in users (e.g. original-size files behind a gallery's "full image" link) are not downloaded; the size shown to anonymous visitors is saved instead
- Images over about 179 megapixels are not downloaded, converted or shown as thumbnails (Pillow safety limit); downloads and conversions count them as failed
- The link filter is plain text matching, not a pattern or regular expression
- Sites behind Cloudflare or similar bot checks are supported: the app will bypass these checks

## Technical Decisions

- It will be a Windows 11 application that can be launched locally without having to install
- Python with Tkinter UI; httpx, beautifulsoup4 and Pillow. Single file `app.py`
- uv manages the app's own Python environment 
- `launch.bat` starts the app and prompts the user before installing uv or creating the environment
- Crawl and PNG conversion run in a background thread and talk to the UI through a queue; prompts (Replace/Skip, delete originals) are shown by the UI thread while the worker waits for the answer
- Pages are fetched by streaming and only read if they are HTML, so links to large non-HTML files are not downloaded
- Pages that are protected by Cloudflare bot checking will not prevent downloading of images


## Coding standards

1. Use latest versions of libraries and idiomatic approaches as of today
2. Keep it simple - NEVER over-engineer, ALWAYS simplify, NO unnecessary defensive programming. No extra features - focus on simplicity.
3. Be concise. Keep README minimal. IMPORTANT: no emojis ever
4. When hitting issues, always identify root cause before trying a fix. Do not guess. Prove with evidence, then fix the root cause.

## Working documentation

All documents for planning and executing this project will be in the docs/ directory.