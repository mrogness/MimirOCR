<!-- @file Explain text-only and original-page transcription exports, source requirements, and download names. -->
<template>
  <section id="exporting" class="scroll-mt-6 space-y-5" aria-labelledby="exporting-title">
    <header>
      <p class="text-xs font-semibold uppercase tracking-wide text-brand-500">Finishing a project</p>
      <h2 id="exporting-title" class="mt-1 text-xl font-semibold text-brand-900">
        Choose an export for its intended use
      </h2>
      <p class="mt-2 max-w-3xl text-sm leading-6 text-brand-600">
        Export settings do not change the corrected transcription stored in the project, so you can create more than one
        version for different audiences.
      </p>
    </header>

    <div class="grid gap-4 lg:grid-cols-3">
      <div class="rounded border border-brand-200 bg-white p-5">
        <h3 class="font-semibold text-brand-900">Text-only comparison</h3>
        <p class="mt-2 text-sm leading-6 text-brand-600">
          Use Preserve line layout with automatic fitting when you need to compare the scan and transcription page by
          page and line by line.
        </p>
        <RouterLink :to="{ name: 'info', hash: '#preserve-line-layout' }"
          class="mt-3 inline-block text-sm font-medium text-brand-700 underline underline-offset-2 hover:text-brand-900">
          Preserve-layout details
        </RouterLink>
      </div>

      <div class="rounded border border-brand-200 bg-white p-5">
        <h3 class="font-semibold text-brand-900">For reading</h3>
        <p class="mt-2 text-sm leading-6 text-brand-600">
          Use Reflow for reading when natural paragraphs matter more than preserving historical line breaks and page
          correspondence.
        </p>
        <RouterLink :to="{ name: 'info', hash: '#reflow-for-reading' }"
          class="mt-3 inline-block text-sm font-medium text-brand-700 underline underline-offset-2 hover:text-brand-900">
          Reading-layout details
        </RouterLink>
      </div>

      <div class="rounded border border-brand-200 bg-white p-5">
        <h3 class="font-semibold text-brand-900">Original layout and illustrations</h3>
        <p class="mt-2 text-sm leading-6 text-brand-600">
          Use Original PDF + transcription to place corrected text over its original lines, with white backing.
          Columns, headings, and illustrations retain their positions; text is selectable. Placement follows the
          saved line geometry, while insertion order follows the recorded reading order within each output page.
        </p>
        <RouterLink :to="{ name: 'info', hash: '#original-pdf-transcription' }"
          class="mt-3 inline-block text-sm font-medium text-brand-700 underline underline-offset-2 hover:text-brand-900">
          Original-PDF export details
        </RouterLink>
      </div>
    </div>

    <div class="rounded border border-brand-200 bg-white p-5 text-sm leading-6 text-brand-600">
      <h3 class="font-semibold text-brand-900">Using Original PDF + transcription</h3>
      <p class="mt-2">
        This format requires the original PDF and positioned OCR lines. It fits every corrected line into its saved
        box, so long corrections may appear small. Maximum text size caps that fitting. Source page dimensions are
        retained; paper size, margins, and line spacing do not apply. It uses the saved OCR result, so later mask
        edits do not move the existing transcription.
      </p>
      <p class="mt-2">
        One page per scan keeps each full source page. Two-page spread per scan creates left and right halves,
        including empty sides. If a line or heading crosses the center split, choose One page per scan to keep it
        intact. A newspaper with several columns can still be a single page.
      </p>
      <p class="mt-2">
        The export button shows Exporting 0/x while preparing the original pages, then counts each completed
        output page. Split spreads count as two pages, including empty sides. At x/x, Finishing PDF… means
        the pages are constructed and the file is being finalized for download. Keep the project open until
        the download starts.
      </p>
      <p class="mt-2">
        Original content outside transcribed line boxes stays visible. Excluding an area from OCR does not erase it
        from this export. Visible source annotations are flattened into the background; interactive links and form
        behavior are not retained. PDF readers can apply their own copy-and-paste ordering; use Reflow for reading
        when you need a continuous transcript.
      </p>
    </div>

    <div class="rounded border border-brand-200 bg-brand-50/60 p-5">
      <h3 class="font-semibold text-brand-900">Before selecting Export PDF</h3>
      <ul class="mt-3 grid gap-2 text-sm leading-6 text-brand-700 sm:grid-cols-2">
        <li>• Check page and line order.</li>
        <li>• Review remaining suspicious characters.</li>
        <li>• Choose the layout and confirm One page per scan or Two-page spread per scan.</li>
        <li>• Confirm modernization and the formatting options available for that layout.</li>
      </ul>
      <p class="mt-3 text-sm leading-6 text-brand-700">
        Every PDF uses the saved project name with hyphens instead of spaces and the suffix -export.pdf.
        For example, Hvilken Retning downloads as <strong>Hvilken-Retning-export.pdf</strong>.
        Rename the project in Settings before exporting to change the name.
      </p>
    </div>
  </section>
</template>
