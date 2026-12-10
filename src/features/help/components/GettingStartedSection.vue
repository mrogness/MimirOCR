<script setup>
/** @file Present the basic project creation, PDF selection, OCR, review, and export workflow. */
const quickstartSteps = [
  'Select Add Project, choose a project name, and open the new workspace.',
  'Select your PDF in Settings. Check Processing DPI and Source page layout; adjust binarization beside the preview.',
  'Use Add text region or Exclude area to choose what to recognize. For columns or articles, record the region reading order.',
  'Select Upload and Run OCR for a new PDF, or Run OCR to reuse the saved PDF. The Progress sidebar opens while processing runs.',
  'Open Output Review and correct line order, unwanted lines, and transcription errors.',
  'Export a text-only comparison, a reflowed reading copy, or the original PDF with positioned transcription.',
]
</script>

<template>
  <section id="getting-started" class="scroll-mt-6 space-y-5" aria-labelledby="getting-started-title">
    <header>
      <p class="text-xs font-semibold uppercase tracking-wide text-brand-500">Start here</p>
      <h2 id="getting-started-title" class="mt-1 text-xl font-semibold text-brand-900">
        From scanned Fraktur to editable text
      </h2>
      <p class="mt-2 max-w-3xl text-sm leading-6 text-brand-600">
        MimirOCR is a desktop application for transcribing printed Dano-Norwegian Fraktur into Latin-script text.
        All processing happens locally, and resulting predictions can be reviewed alongside the source text.
      </p>
    </header>

    <div class="rounded border border-brand-200 bg-white p-5">
      <h3 class="text-base font-semibold text-brand-900">Quickstart</h3>
      <ol class="mt-4 grid gap-3 md:grid-flow-col md:grid-cols-2 md:grid-rows-3">
        <li v-for="(step, index) in quickstartSteps" :key="step" class="flex gap-3 text-sm leading-6 text-brand-700">
          <span
            class="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-brand-900 text-xs font-bold text-white">
            {{ index + 1 }}
          </span>
          <span>{{ step }}</span>
        </li>
      </ol>
    </div>
    <div class="rounded border border-brand-200 bg-brand-50/60 p-5 text-sm leading-6 text-brand-700">
      <h3 class="font-semibold text-brand-900">Settings, preview, and progress</h3>
      <p class="mt-2">
        Settings stays open when you select a PDF. Use the Settings and Progress tabs on the left rail
        to switch panels. Back to preview, Escape, or clicking outside an open panel collapses it.
        Page navigation and zoom stay in the preview header; binarization and OCR area tools sit beside the page.
      </p>
      <p class="mt-2">
        PDFs are copied into the project and stay available after you close the application. Change processing
        settings and select Run OCR to reuse the saved PDF. A successful rerun replaces the current transcription
        and corrections; a processing failure retains the previous review output. Replace PDF selects a new
        document; uploading it clears the old output and removes the previous stored copy. Your original file
        is never deleted. Replacing a PDF is unavailable while OCR is running.
      </p>
      <p class="mt-2">
        Reopening a completed project opens Progress so you can select Open Output Review immediately.
        A project with an active OCR job reconnects to its progress. Switching to Settings during a run
        keeps that panel open while progress updates continue.
      </p>
    </div>
  </section>
</template>
