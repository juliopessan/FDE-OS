"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { CloseIcon, PlayIcon } from "@/components/Icon";

/**
 * The demo film, opened over the landing page at nearly full screen.
 *
 * On a first visit it opens by itself a few seconds after the hero lands,
 * playing without sound — browsers refuse to autoplay with audio, and a film
 * that starts mid-page shouting would be worse anyway. A large "Watch with
 * sound" button restarts it from the beginning with audio and controls.
 * Opened deliberately (the hero's "Watch the demo"), it plays with sound
 * straight away.
 *
 * It opens by itself once per browser session: each new visit — which on the
 * password-protected server is each sign-in — opens it again, but moving
 * around within a visit does not. (It was once per browser, forever; after
 * the first viewing a returning visitor never saw it again and read that as
 * the video failing to load.) Under prefers-reduced-motion it never opens by
 * itself and never autoplays.
 *
 * The player is a native <dialog>: Escape, focus containment and the backdrop
 * come from the browser rather than from code here.
 */

const VIDEO = "/demo/fde-os-demo.mp4";
const POSTER = "/demo/fde-os-demo-poster.jpg";
const OPEN_EVENT = "fde:open-demo";
const SEEN_KEY = "fde-demo-teaser-dismissed";
const AUTO_OPEN_DELAY_MS = 3500;

/** Opens the player with sound, from anywhere on the page. */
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

function rememberSeen() {
  try {
    sessionStorage.setItem(SEEN_KEY, "1");
  } catch {
    // Storage blocked (policy): the film may open by itself again on the next
    // page load — the worst case, and an acceptable one.
  }
}

function alreadySeen() {
  try {
    return sessionStorage.getItem(SEEN_KEY) === "1";
  } catch {
    return false;
  }
}

export function DemoTeaser() {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  // True while the film plays as a silent teaser, waiting for "with sound".
  const [silent, setSilent] = useState(false);

  const show = useCallback((withSound: boolean) => {
    const dialog = dialogRef.current;
    const video = videoRef.current;
    if (!dialog || !video || dialog.open) return;
    rememberSeen();
    setSilent(!withSound);
    video.muted = !withSound;
    video.currentTime = 0;
    dialog.showModal();
    video.play().catch(() => {
      // Refused (rare with muted; possible with sound): the controls are there.
    });
  }, []);

  const playWithSound = () => {
    const video = videoRef.current;
    if (!video) return;
    setSilent(false);
    video.muted = false;
    video.currentTime = 0;
    video.play().catch(() => {});
  };

  useEffect(() => {
    const onOpen = () => show(true);
    window.addEventListener(OPEN_EVENT, onOpen);

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const timer =
      reducedMotion || alreadySeen()
        ? undefined
        : window.setTimeout(() => show(false), AUTO_OPEN_DELAY_MS);

    return () => {
      window.removeEventListener(OPEN_EVENT, onOpen);
      window.clearTimeout(timer);
    };
  }, [show]);

  return (
    <dialog
      ref={dialogRef}
      aria-label="FDE OS demo"
      onClose={() => videoRef.current?.pause()}
      // A click that lands on the dialog itself, not its content, is a click
      // on the backdrop.
      onClick={(e) => {
        if (e.target === dialogRef.current) dialogRef.current?.close();
      }}
      // As large as the screen allows while keeping 16:9 and room for the
      // close control: 94% of the width, or 86% of the height, whichever binds.
      // The backdrop is fixed black, not the ink token, which flips light in
      // the dark theme — a film wants a dark surround in both.
      className="p-0 bg-transparent max-w-none max-h-none overflow-visible w-[min(94vw,calc(86vh*16/9))] backdrop:bg-black/90 backdrop:backdrop-blur-[3px]"
    >
      <div className="relative">
        <video
          ref={videoRef}
          src={VIDEO}
          poster={POSTER}
          controls={!silent}
          playsInline
          preload="metadata"
          className="block w-full aspect-video bg-black shadow-2xl"
        />

        {silent && (
          <button
            type="button"
            onClick={playWithSound}
            className="group absolute inset-0 flex flex-col items-center justify-center gap-5 bg-black/30 hover:bg-black/20 transition-colors"
          >
            <span className="flex items-center justify-center w-20 h-20 sm:w-24 sm:h-24 rounded-full bg-lime text-black shadow-2xl group-hover:scale-105 transition-transform">
              <PlayIcon size={30} />
            </span>
            <span className="mono-face text-label sm:text-small tracking-[0.18em] uppercase text-white bg-black/60 px-4 py-2">
              Watch with sound · 1:50
            </span>
          </button>
        )}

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
  );
}
