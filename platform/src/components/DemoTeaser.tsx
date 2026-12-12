"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { CloseIcon, PlayIcon } from "@/components/Icon";

/**
 * The demo video, in two forms: a small teaser that slides into the corner of
 * the landing page and plays a silent loop of the film, and a full-size player
 * that opens over the page with sound and controls.
 *
 * The teaser waits a few seconds before it appears, so the hero lands first,
 * and it goes away for good once it has been dismissed or watched — a corner
 * card that returns on every visit stops being an invitation and becomes
 * furniture. Under prefers-reduced-motion it shows the still frame instead of
 * the loop.
 *
 * The player is a native <dialog>: Escape, focus containment and the backdrop
 * come from the browser rather than from code here.
 */

const VIDEO = "/demo/fde-os-demo.mp4";
const POSTER = "/demo/fde-os-demo-poster.jpg";
const OPEN_EVENT = "fde:open-demo";
const DISMISSED_KEY = "fde-demo-teaser-dismissed";
const TEASER_DELAY_MS = 3500;

/** Opens the player from anywhere on the page (the hero button uses it). */
export function openDemo() {
  window.dispatchEvent(new Event(OPEN_EVENT));
}

export function DemoButton({ className = "" }: { className?: string }) {
  return (
    <button type="button" onClick={openDemo} className={className}>
      <span className="inline-flex items-center gap-2">
        <PlayIcon size={12} />
        Watch the demo
      </span>
    </button>
  );
}

function remember() {
  try {
    localStorage.setItem(DISMISSED_KEY, "1");
  } catch {
    // Storage blocked (private window, policy): the teaser just returns next
    // visit, which is the worst case and an acceptable one.
  }
}

export function DemoTeaser() {
  const [teaser, setTeaser] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(false);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const playerRef = useRef<HTMLVideoElement>(null);

  const open = useCallback(() => {
    const dialog = dialogRef.current;
    if (!dialog || dialog.open) return;
    // Watching it is as good as dismissing it: the card has done its job.
    setTeaser(false);
    remember();
    dialog.showModal();
    playerRef.current?.play().catch(() => {
      // Autoplay with sound can be refused; the controls are right there.
    });
  }, []);

  useEffect(() => {
    setReducedMotion(window.matchMedia("(prefers-reduced-motion: reduce)").matches);

    let dismissed = false;
    try {
      dismissed = localStorage.getItem(DISMISSED_KEY) === "1";
    } catch {
      // No storage: treat as a first visit.
    }
    const timer = dismissed
      ? undefined
      : window.setTimeout(() => setTeaser(true), TEASER_DELAY_MS);

    window.addEventListener(OPEN_EVENT, open);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener(OPEN_EVENT, open);
    };
  }, [open]);

  function dismiss() {
    setTeaser(false);
    remember();
  }

  return (
    <>
      {teaser && (
        <aside
          aria-label="Product demo"
          className="rise fixed bottom-4 right-4 sm:bottom-6 sm:right-6 z-40 w-[248px] sm:w-[304px] bg-ink dark:bg-inksoft text-paper2 shadow-2xl ring-1 ring-paper2/10"
        >
          <button
            type="button"
            onClick={open}
            className="group block w-full text-left"
            aria-label="Play the FDE OS demo, 1 minute 50 seconds"
          >
            <div className="relative aspect-video overflow-hidden bg-ink">
              {reducedMotion ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={POSTER} alt="" className="w-full h-full object-cover" />
              ) : (
                <video
                  src={VIDEO}
                  poster={POSTER}
                  muted
                  autoPlay
                  loop
                  playsInline
                  preload="metadata"
                  aria-hidden="true"
                  className="w-full h-full object-cover"
                />
              )}
              <span className="absolute inset-0 flex items-center justify-center bg-ink/25 group-hover:bg-ink/10 transition-colors">
                <span className="flex items-center justify-center w-11 h-11 rounded-full bg-lime text-ink shadow-lg group-hover:scale-105 transition-transform">
                  <PlayIcon size={16} />
                </span>
              </span>
            </div>
            <div className="px-4 py-3">
              <div className="mono-face text-label tracking-[0.16em] uppercase text-paper2/60">
                Demo · 1:50
              </div>
              <div className="mt-1 text-small font-medium leading-snug">
                One engagement, from intake to Enterprise Report.
              </div>
            </div>
          </button>
          <button
            type="button"
            onClick={dismiss}
            aria-label="Dismiss the demo teaser"
            className="absolute top-2 right-2 flex items-center justify-center w-7 h-7 rounded-full bg-ink/70 text-paper2/80 hover:text-paper2 hover:bg-ink transition-colors"
          >
            <CloseIcon size={13} />
          </button>
        </aside>
      )}

      <dialog
        ref={dialogRef}
        aria-label="FDE OS demo"
        onClose={() => playerRef.current?.pause()}
        // A click that lands on the dialog itself, not its content, is a click
        // on the backdrop.
        onClick={(e) => {
          if (e.target === dialogRef.current) dialogRef.current?.close();
        }}
        // Fixed black, not the ink token: ink flips to a light colour in the dark
        // theme, and a film wants a dark surround in both.
        className="p-0 bg-transparent w-[min(1100px,92vw)] max-w-none backdrop:bg-black/85 backdrop:backdrop-blur-[2px]"
      >
        <div className="relative">
          <video
            ref={playerRef}
            src={VIDEO}
            poster={POSTER}
            controls
            playsInline
            preload="none"
            className="block w-full aspect-video bg-black"
          />
          <button
            type="button"
            onClick={() => dialogRef.current?.close()}
            aria-label="Close the demo"
            className="absolute -top-11 right-0 flex items-center gap-2 mono-face text-label tracking-[0.14em] uppercase text-white/75 hover:text-white transition-colors"
          >
            Close <CloseIcon size={13} />
          </button>
        </div>
      </dialog>
    </>
  );
}
