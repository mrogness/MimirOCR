# Select the OCR area

Project settings open while choosing a PDF, then collapse to the **Settings** rail
on the left. Use that rail to reopen the panel for changing the source file,
processing options, or project name. **Back to preview**, Escape, or clicking
outside the panel closes it. The preview stays mounted, preserving its selected
page, zoom, and mask edits while settings are opened and closed.

Page navigation, zoom, and **OCR area** controls are grouped in a scrollable
sidebar to the right of the preview. In narrow windows, the controls move beneath
the canvas and scroll independently so the page remains accessible.

Before submitting a PDF, use **OCR area** in that sidebar:

1. Leave **Apply edits to: All pages** selected to edit the shared mask.
2. Choose **Keep area** and drag a rectangle around the text to retain. Only one
   inclusion rectangle is used; drawing another replaces it. Without an inclusion
   rectangle, the whole page is eligible for OCR.
3. Choose **Exclude area** and drag as many rectangles as needed over headers,
   page numbers, illustrations, or other unwanted content.
4. Choose **Select / move**, then select a rectangle to move it or resize its
   corner handles. **Delete selected** removes that rectangle. Escape cancels an
   unfinished gesture; Delete or Backspace removes the selected rectangle when
   the editor has keyboard focus.
5. Navigate to another page to check the shared mask. For an exception, choose
   **This page only**, then edit. The first edit copies the shared mask into a
   complete page override. Later shared edits leave that override unchanged.
6. **Clear area** removes all rectangles in the selected scope. On a page override,
   this deliberately enables the whole page. **Use shared mask** removes the
   override and restores inheritance.

The editor displays the mask for the selected editing scope. When editing the
shared mask on a page with an override, a notice explains that the override still
controls that page's OCR; switch to **This page only** to inspect it.

Masks are saved with the project's other settings on this computer. Reselecting
the same source file keeps them; selecting a file with a different name, size, or
modification time resets them. As with the existing processing workflow, select
the source PDF before submitting another OCR run. Edits apply to the next run;
they do not modify existing transcripts or corrections. Controls are locked while
OCR is active or submission is in progress.

## One page or two-page spread

**Source page layout** is available in both project settings and the export
dialog, with the same choices: **One page per scan** and **Two-page spread per
scan**. They edit one saved preference for the current project. Changing either
control immediately updates the other and the preview's layout summary; opening
and closing the panels does not reset it. The preference stays separate for each
project. The export request uses the displayed choice, rather than replacing it
with a hidden default. This control describes the source scan; it is separate
from output paper size and the preserve-lines/reflow export choice.

## Processing and coordinates

The original PDF and full-size page preview remain intact. Kraken receives a
working copy with excluded pixels painted white, and Calamari's line crops come
from that same copy. Text crossing a mask boundary is clipped at that boundary;
avoid drawing through characters you want to retain. A fully excluded page has
no recognized lines. These masks select OCR input; they are not PDF redactions.

Rectangles use normalized coordinates relative to the displayed PDF page after
its PDF rotation and crop box. They therefore scale with DPI, page dimensions,
and preview zoom. Differently aligned pages may require overrides. No additional
runtime packages are required.

The job API accepts `config.page_masks` with a `default_mask` and a `pages` mapping
keyed by **one-based source page numbers**. Each page mask has nullable `include`
and an `exclude` array. Rectangles contain `x0`, `y0`, `x1`, `y1`, each between 0
and 1, with positive width and height. Empty overrides mean the entire page.
The configuration also travels in worker initialization and the exported project
JSON. SQLite review page IDs are not used to identify overrides.

## Manual check

- Exclude a running header on a multi-page PDF; confirm all ordinary pages omit it.
- Override one page, then change the shared mask; confirm the exception stays intact.
- Check moving and resizing after zooming and scrolling, including reversed drags.
- Check a rotated PDF and PDFs with differently sized pages.
- Change DPI and verify the mask stays aligned; reopen the project to verify saving.
- Reprocess and inspect line crops and text near boundaries, then remove the masks
  and verify the full page can be recognized again.
