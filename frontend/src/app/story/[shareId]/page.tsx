"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  Calendar,
  Download,
  Globe,
  Loader2,
  Printer,
  Users,
} from "lucide-react";
import { API_BASE } from "@/lib/api";
import { PrivacyReport } from "@/components/PrivacyReport";

interface StoryChapterData {
  season: string;
  title: string;
  narrative: string;
  highlights?: string[];
  cited_evidence_ids?: string[];
}

interface StoryData {
  share_id: string;
  dataset_id: string;
  audience: string;
  title: string;
  chapters: StoryChapterData[];
  what_i_learned: string[];
  excluded_count: number;
  included_evidence_ids: string[];
  check_passed: boolean;
  check_details?: Record<string, any>;
  stale: boolean;
  created_at: string;
  url: string;
  markdown: string;
}

function formatPublishedDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString("en-US", {
    year: "numeric",
    month: "long",
    day: "numeric",
  });
}

function buildSlug(title: string): string {
  const slug = title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return slug || "year-in-review-story";
}

export default function StorySharePage() {
  const params = useParams();
  const shareId = typeof params?.shareId === "string" ? params.shareId : "";

  const [story, setStory] = useState<StoryData | null>(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!shareId) {
      setNotFound(true);
      setLoading(false);
      return;
    }

    let cancelled = false;
    async function load() {
      setLoading(true);
      setNotFound(false);
      setError(null);
      try {
        const res = await fetch(`${API_BASE}/api/story/${encodeURIComponent(shareId)}`, {
          cache: "no-store",
        });
        if (res.status === 404) {
          if (!cancelled) {
            setNotFound(true);
            setLoading(false);
          }
          return;
        }
        if (!res.ok) {
          throw new Error(`Could not load story (${res.status})`);
        }
        const data: StoryData = await res.json();
        if (!cancelled) {
          setStory(data);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load story.");
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, [shareId]);

  const handleDownloadMarkdown = () => {
    if (!story) return;
    const blob = new Blob([story.markdown || ""], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${buildSlug(story.title)}.md`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  const handlePrint = () => {
    window.print();
  };

  if (loading) {
    return (
      <main className="mx-auto max-w-3xl px-6 py-24 text-center">
        <Loader2 className="mx-auto h-7 w-7 animate-spin text-muted" />
        <p className="mt-4 text-sm text-muted">Loading published story…</p>
      </main>
    );
  }

  if (notFound || (!story && !error)) {
    return (
      <main className="mx-auto max-w-xl px-6 py-24 text-center">
        <p className="font-mono text-xs uppercase tracking-[0.2em] text-muted">404 · Not Found</p>
        <h1 className="mt-3 font-serif text-3xl text-ink">This story could not be found</h1>
        <p className="mt-3 text-sm leading-relaxed text-muted">
          The link may be incorrect, or this story was never published after a privacy check.
        </p>
        <Link
          href="/"
          className="mt-8 inline-flex items-center gap-2 rounded-lg border border-rule bg-white px-4 py-2 text-sm font-medium text-ink transition hover:bg-[#f4f1ea]"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to Year in Review
        </Link>
      </main>
    );
  }

  if (error || !story) {
    return (
      <main className="mx-auto max-w-xl px-6 py-24 text-center">
        <h1 className="font-serif text-2xl text-ink">Unable to load story</h1>
        <p className="mt-2 text-sm text-muted">{error || "An unexpected error occurred."}</p>
        <Link
          href="/"
          className="mt-6 inline-flex items-center gap-2 rounded-lg border border-rule bg-white px-4 py-2 text-sm font-medium text-ink transition hover:bg-[#f4f1ea]"
        >
          <ArrowLeft className="h-4 w-4" />
          Return home
        </Link>
      </main>
    );
  }

  const isPublic = story.audience.toLowerCase() === "public";

  return (
    <main className="mx-auto max-w-3xl px-6 py-10 sm:py-14 print:max-w-none print:px-8 print:py-6">
      <div className="mb-6 flex items-center justify-between gap-4 print:hidden">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-sm text-muted transition hover:text-ink"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to workspace
        </Link>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleDownloadMarkdown}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rule bg-white px-3.5 py-2 text-sm font-medium text-ink shadow-sm transition hover:bg-[#f4f1ea]"
          >
            <Download className="h-4 w-4" />
            Download story (.md)
          </button>
          <button
            type="button"
            onClick={handlePrint}
            className="inline-flex items-center gap-1.5 rounded-lg bg-ink px-3.5 py-2 text-sm font-medium text-paper shadow-sm transition hover:bg-ink/90"
          >
            <Printer className="h-4 w-4" />
            Print / Save PDF
          </button>
        </div>
      </div>

      {story.stale && (
        <div
          role="alert"
          className="mb-6 flex items-start gap-3 rounded-xl border border-amber-300 bg-amber-50 px-5 py-4 text-amber-950 print:border-amber-400 print:shadow-none"
        >
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-700" aria-hidden="true" />
          <div>
            <p className="font-serif text-base font-medium text-amber-950">This story is stale</p>
            <p className="mt-0.5 text-sm text-amber-900/90">
              Privacy tiers or overrides have changed since this edition was published. Please regenerate it before sharing further.
            </p>
          </div>
        </div>
      )}

      <article className="rounded-2xl border border-rule bg-white px-7 py-10 shadow-sm sm:px-12 sm:py-14 print:rounded-none print:border-0 print:px-0 print:py-2 print:shadow-none">
        <header className="border-b border-rule pb-8">
          <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-rule bg-paper px-3 py-1 font-medium text-ink">
              {isPublic ? (
                <Globe className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
              ) : (
                <Users className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
              )}
              {isPublic ? "Public Edition" : "Team Edition"}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
              Published {formatPublishedDate(story.created_at)}
            </span>
            <span className="font-mono text-[11px] uppercase tracking-wider text-muted/80">
              ID: {story.share_id}
            </span>
          </div>

          <h1 className="mt-5 font-serif text-4xl font-normal tracking-tight text-ink sm:text-5xl leading-[1.12]">
            {story.title}
          </h1>
          <p className="mt-4 max-w-2xl text-base leading-relaxed text-muted">
            A read-only seasonal reflection distilled strictly from approved records for a{" "}
            <span className="font-medium text-ink">{story.audience}</span> audience.
          </p>
        </header>

        <div className="mt-8">
          <PrivacyReport
            excludedCount={story.excluded_count}
            checkPassed={story.check_passed}
            checkDetails={story.check_details}
            audience={story.audience}
            stale={story.stale}
          />
        </div>

        <div className="mt-12 space-y-12">
          {(story.chapters || []).map((chapter, idx) => {
            const citedCount = chapter.cited_evidence_ids?.length || 0;
            const highlights = chapter.highlights || [];
            return (
              <section
                key={`${chapter.season}-${idx}`}
                className="break-inside-avoid border-t border-rule/80 pt-8 first:border-t-0 first:pt-0"
              >
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <p className="font-mono text-xs font-medium uppercase tracking-[0.2em] text-muted">
                    {chapter.season || `Chapter ${idx + 1}`}
                  </p>
                  {citedCount > 0 && (
                    <span className="text-xs text-muted">
                      {citedCount} approved source{citedCount === 1 ? "" : "s"}
                    </span>
                  )}
                </div>

                <h2 className="mt-2 font-serif text-2xl font-normal tracking-tight text-ink sm:text-3xl">
                  {chapter.title}
                </h2>

                <div className="mt-4 space-y-4 font-sans text-[15.5px] leading-[1.75] text-ink/90">
                  {String(chapter.narrative || "")
                    .split(/\n{2,}/)
                    .filter((p) => p.trim())
                    .map((para, pIdx) => (
                      <p key={pIdx}>{para.trim()}</p>
                    ))}
                </div>

                {highlights.length > 0 && (
                  <ul className="mt-5 space-y-2.5 border-l-2 border-rule pl-5">
                    {highlights.map((item, hIdx) => (
                      <li
                        key={hIdx}
                        className="font-sans text-[14.5px] leading-relaxed text-ink/85"
                      >
                        {item}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            );
          })}
        </div>

        {(story.what_i_learned || []).length > 0 && (
          <section className="mt-14 break-inside-avoid rounded-xl border border-rule bg-paper/70 px-6 py-7 sm:px-8 print:bg-white">
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-muted">Closing</p>
            <h2 className="mt-1.5 font-serif text-2xl font-normal text-ink">What I Learned</h2>
            <ul className="mt-4 space-y-3">
              {story.what_i_learned.map((lesson, lIdx) => (
                <li
                  key={lIdx}
                  className="flex items-start gap-3 font-sans text-[15px] leading-relaxed text-ink/90"
                >
                  <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-ink/50" />
                  <span>{lesson}</span>
                </li>
              ))}
            </ul>
          </section>
        )}

        <footer className="mt-12 flex flex-wrap items-center justify-between gap-2 border-t border-rule pt-6 text-xs text-muted">
          <span>Generated by Year-in-Review Analyst</span>
          <span>
            {story.included_evidence_ids?.length || 0} cited record
            {(story.included_evidence_ids?.length || 0) === 1 ? "" : "s"} ·{" "}
            {story.excluded_count} excluded
          </span>
        </footer>
      </article>
    </main>
  );
}
