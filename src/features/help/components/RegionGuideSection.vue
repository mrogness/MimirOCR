<!-- @file Explain shared/page-specific OCR areas, rectangle editing, and click-recorded reading order. -->
<template>
  <section id="ocr-regions" class="scroll-mt-6 space-y-5" aria-labelledby="ocr-regions-title">
    <header>
      <p class="text-xs font-semibold uppercase tracking-wide text-brand-500">Before processing</p>
      <h2 id="ocr-regions-title" class="mt-1 text-xl font-semibold text-brand-900">OCR areas and reading order</h2>
      <p class="mt-2 max-w-3xl text-sm leading-6 text-brand-600">
        Use Specify OCR Area beside the PDF preview to include text blocks or exclude unwanted content.
        These choices affect the next OCR run. They do not crop or redact the original PDF.
      </p>
    </header>

    <div class="grid gap-4 lg:grid-cols-2">
      <article class="rounded border border-brand-200 bg-white p-5">
        <h3 class="font-semibold text-brand-900">Choose where edits apply</h3>
        <p class="mt-2 text-sm leading-6 text-brand-600">
          All pages is the default and edits the shared mask. Choose This page only to make an exception.
          The first page-specific edit copies the shared mask. Later edits with the All pages setting on leave that exception unchanged.
          Clicking the use shared mask button reverts the exception to the all pages setting.
        </p>
      </article>
      <article class="rounded border border-brand-200 bg-white p-5">
        <h3 class="font-semibold text-brand-900">Include text regions</h3>
        <p class="mt-2 text-sm leading-6 text-brand-600">
          With no inclusion boxes, the whole page is eligible for OCR. Select Add text region and draw around
          a column, heading, or article. Add more boxes to recognize several separate blocks. Once regions exist,
          only their contents are eligible; the rest of the page is dimmed in the preview.
          Include complete lines with some margin around the text.
        </p>
      </article>
      <article class="rounded border border-brand-200 bg-white p-5">
        <h3 class="font-semibold text-brand-900">Exclude unwanted areas</h3>
        <p class="mt-2 text-sm leading-6 text-brand-600">
          Select Exclude area and draw over page numbers, running headers, illustrations, or other material to skip.
          Exclusions apply inside text regions too. They remove text from OCR input while leaving the original
          scan intact. Avoid drawing through characters you want to keep.
        </p>
      </article>
      <article class="rounded border border-brand-200 bg-white p-5">
        <h3 class="font-semibold text-brand-900">Adjust or clear rectangles</h3>
        <p class="mt-2 text-sm leading-6 text-brand-600">
          Choose Select / move to reposition a box or resize its corner handles. Delete selected removes the most recently clicked or drawn box.
          Pressing the Delete or Backspace key also works.
          Clear area removes all inclusion and exclusion boxes either for all pages or for the current page, depending on the selected scope. With no boxes left,
          the whole page is eligible again.
        </p>
      </article>
    </div>

    <article class="rounded border border-brand-200 bg-brand-50/60 p-5">
      <h3 class="font-semibold text-brand-900">Record the order of columns or articles</h3>
      <ol class="mt-3 list-decimal space-y-2 pl-5 text-sm leading-6 text-brand-700">
        <li>Draw at least two text regions in the desired scope. Their initial order follows drawing order.</li>
        <li>Select Record reading order, then click the regions directly on the page in the order they should be read.</li>
        <li>Each clicked region receives its new number. Undo last click removes the most recent choice.</li>
        <li>After every region has been clicked, select Finish reading order to save the sequence.</li>
      </ol>
      <p class="mt-3 text-sm leading-6 text-brand-600">
        The saved numbers remain on the page. Cancel recording or Escape keeps the previous order; changing pages
        also cancels an unfinished recording. Overlapping text belongs to the first region that includes it,
        so avoid overlapping boxes when they should represent separate columns.
      </p>
    </article>

    <p class="text-sm leading-6 text-brand-600">
      These masks are saved with the project's settings, meaning that they will be available for future use within the same project.
      Check several pages when using a shared mask, as some pages may have different layouts or slight location variation from scanning.
      Some invalid line detections can be skipped, so inspect the review output for missing text even when processing completes.
      This is typically due to overly small inclusions.
    </p>
  </section>
</template>
