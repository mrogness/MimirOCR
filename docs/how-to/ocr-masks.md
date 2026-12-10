# Select the OCR area

Project settings stay open when a PDF is selected. Collapse them
manually using the **Settings** rail on the left. Use that rail to reopen the
panel for changing the source file,
processing options, or project name. **Back to preview**, Escape, or clicking
outside the panel closes it. The preview stays mounted, preserving its selected
page, zoom, and mask edits while sidebar panels are opened and closed.

The **Progress** rail opens a second panel with OCR progress, elapsed time, page
counts, errors, and **Open Output Review**. **Run OCR** (or **Upload and Run OCR** for a selected file) opens it
immediately. Reopening a project with a previous run also opens Progress, making
completed output available for review without submitting again. Active jobs
reconnect there automatically. Switch between Settings and Progress or collapse
either panel; ordinary progress updates keep your chosen panel open.

The project keeps an application-owned copy of its PDF. Reopening it restores
the saved preview; **Run OCR** reuses that copy with the current masks, DPI, and
threshold, without uploading again or resetting the DPI recommendation. Previous
review output and corrections remain until a rerun succeeds. **Replace PDF** in
Settings selects another source; **Upload and Run OCR** commits that replacement,
clears the old dataset, and removes the previous stored copy. The user's original
file is never deleted. A replacement must be a valid, unlocked PDF and cannot
be uploaded while OCR or a backend restart owns the runtime.

Page navigation stays in the preview's top-right bar, followed by zoom controls
to its right. Binarization and **OCR area** controls are grouped in a scrollable
sidebar to the right of the preview. The threshold number and slider update the preview and the saved OCR
setting together, without needing to open project settings. DPI and the shared
source-page layout remain in project settings. In narrow windows, the sidebar
moves beneath the canvas and scrolls independently so the page remains accessible.

Before submitting a PDF, use **OCR area** in that sidebar:

1. Leave **Apply edits to: All pages** selected to edit the shared mask.
2. Choose **Add text region** and draw a rectangle around a column, article,
   heading, or other text block. Draw additional rectangles to add more regions.
   Only text inside these regions is eligible for OCR. With no text regions,
   the whole page is eligible. New regions initially follow drawing order.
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

## Record the reading order

1. Draw at least two text regions and choose the desired scope (**All pages** or
   **This page only**).
2. Click **Record reading order**. Existing number badges disappear while recording.
3. Click the text regions in their reading order. The first clicked region gets
   badge **1**, the next gets **2**, and so on. Repeated clicks on the same region
   are ignored. The region list can also be used to reach overlapping regions;
   canvas regions support Enter/Space when focused.
4. Use **Undo last click** for a mistake. **Finish reading order** becomes enabled
   once every region has been selected, then saves the sequence. Number badges
   remain visible afterward to show the saved order.
5. **Cancel recording**, Escape, changing pages, or leaving the editor while
   recording discards the unfinished sequence. Moving, resizing, deleting, scope
   changes, and threshold changes are disabled while recording. Zoom remains usable.

Each explicit region is segmented independently and its lines are recognized
before the next region. Crop geometry is mapped back to the full page for review.
Exclusions apply to all regions. Overlapping pixels belong to the first region
in reading order, so the same text is not recognized twice. Non-overlapping
regions are easiest to use for newspaper columns. Empty regions produce no lines.
Deleting a region renumbers the remaining regions; deleting the final region
restores whole-page eligibility.

The saved sequence controls transcripts, review lines, and both PDF export modes.
Manual region boundaries are retained for reflow. For newspapers, choose **One
page per scan**. With **Two-page spread per scan**, source-line export starts a
new output page when successive explicit regions switch scan sides, preserving
recorded order rather than forcing left-first ordering.

Earlier single-inclusion masks are automatically read as one text region.
Existing OCR results remain unchanged until rerun. Database upgrades add nullable
region membership to existing lines without removing data; deletion/undo retains
membership for newly processed lines.

## Export transcription on the original page

PDF downloads use the project name with spaces replaced by hyphens, followed by
`-export.pdf`: for example, **Hvilken Retning** downloads as
**Hvilken-Retning-export.pdf**. This naming applies to every PDF export layout.

Choose **Original PDF + transcription** in the export dialog to place corrected
text at the saved OCR line positions. This export keeps columns, illustrations,
and the visible source page dimensions. Each transcribed line receives white
backing for readability. Original content outside those line boxes stays visible;
OCR exclusions are not PDF redactions. The review screen is unchanged.

The original file is never modified. The export uses persisted OCR results, so
editing masks after a run does not move existing transcription. Corrections are
included after pending review edits are saved. Historical-character normalization
still follows the export controls. A Unicode font is embedded when a line needs
characters outside the selected font; unsupported characters cause an explicit
error rather than replacement with question marks.

**Maximum text size** caps the fitted size. Each whole line is reduced as needed
to fit its source box, so long corrections can appear small. Paper size, margins,
paragraph reflow, and line spacing are inapplicable and hidden in this mode.

The shared **Source page layout** choice still applies. **One page per scan**
keeps the full source page; **Two-page spread per scan** produces its left and
right halves, including empty sides. A recognized line crossing the midpoint
causes an actionable error: choose **One page per scan** to retain it intact.
Within each output page, transcription is inserted in the recorded reading
order. PDF readers can apply their own copy-and-paste ordering; use the reading
copy when a continuous transcript is needed. Visible source annotations are
flattened into the exported background; interactive links and form behavior are
not retained.

During original-page export, the button shows **Exporting 0/x** while preparing
the source, then advances after each output page is fully constructed. Split
spreads count as two pages, including empty sides. **Finishing PDF…** at **x/x**
means page construction is complete and font embedding/compression is finishing.
Keep the project open until the download starts. Leaving the project stops the
browser's download and progress polling; backend rendering may still finish.

The original PDF and usable line coordinates are required. Missing source files,
page mismatches, and unpositioned nonempty lines produce an error with guidance
instead of silently dropping text. Existing text-only exports remain available.

## One page or two-page spread

**Source page layout** is available in both project settings and the export
dialog, with the same choices: **One page per scan** and **Two-page spread per
scan**. They edit one saved preference for the current project. Changing either
control immediately updates the other; opening and closing the panels does not
reset it. The preference stays separate for each project. The export request uses
the displayed choice, rather than replacing it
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
keyed by **one-based source page numbers**. Each page mask has an `include` array
of text-region rectangles **in reading order**, and an `exclude` array. Legacy
single-object or null `include` values are accepted and converted to arrays.
Rectangles contain `x0`, `y0`, `x1`, `y1`, each between 0
and 1, with positive width and height. Empty overrides mean the entire page.
The configuration also travels in worker initialization and the exported project
JSON. SQLite review page IDs are not used to identify overrides.

## Manual check

Region crops receive a small white margin and bounded context. The default
Kraken model resizes its input to 1800 pixels high: feeding it a short heading
directly would magnify the heading and could create an extremely wide input.
For short selections on tall pages, the context now stops at the model's input
height rather than the full page height. For example, a 537 × 674 paragraph on
a 4125 × 5809 page uses a 569 × 1800 canvas; the paragraph keeps its native pixel
scale instead of shrinking to approximately 165 × 208 pixels inside the model.
Small source pages retain their previous scale. Additional white context bounds
the proportional resized image to four million pixels for single-fixed-axis
models, preventing wide, shallow selections from causing runaway enlargement.
This is an image-size bound, not a guarantee on total model memory or runtime.
Unknown/custom models, models with both dimensions fixed, and collections with
mixed fixed axes retain full-page context. Long selections can still be reduced
to the model's fixed dimension. Each nonempty text region is segmented
independently, so several regions can still take longer than one whole-page
pass. Page-specific masks do not affect the other pages' inputs.
Line geometry is clipped back to the selected area, so context cannot add text
outside it.
Invalid baselines (including lengths below Kraken's five-pixel minimum), missing
polygons, and degenerate boundaries are logged and skipped individually in the
default tolerant mode. Later valid lines and regions keep their reading order.
The job's `project.json` records each page's `segmentation.skipped_lines` and
`skipped_line_count` for checking results. Strict `seg_raises_error` mode raises
with page, region, and detection context; unexpected errors still propagate.
Each page also records `segmentation.region_timings` with crop/canvas sizes,
prediction duration, extraction/write duration, and line count. The segmenter
worker logs region starts and completions; worker failures/timeouts include the
log tail to identify the page and region that stalled.

- Draw two newspaper columns, record the right column before the left, and verify
  the transcript, review list, and both PDF exports follow the saved sequence.
- Cancel a partial recording and verify it leaves the saved sequence unchanged.
- Exclude a running header on a multi-page PDF; confirm all ordinary pages omit it.
- Override one page, then change the shared mask; confirm the exception stays intact.
- Check moving and resizing after zooming and scrolling, including reversed drags.
- Check a rotated PDF and PDFs with differently sized pages.
- Change DPI and verify the mask stays aligned; reopen the project to verify saving.
- Reprocess and inspect line crops and text near boundaries, then remove the masks
  and verify the full page can be recognized again.
