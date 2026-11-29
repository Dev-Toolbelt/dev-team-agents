import { useEffect, useRef, useState } from "react";

import { isPreviewUrl } from "./fileKind.js";

/** Where the thumbnail of one file stands. */
export type PreviewState =
  | { readonly phase: "loading" }
  | { readonly phase: "ready"; readonly url: string }
  | { readonly phase: "none" };

/** Thumbnail requests in flight at once; the rest wait their turn, in the order the ids were given. */
export const PREVIEW_CONCURRENCY = 3;

/** What a thumbnail request answers: a data URL, or `{ ok: false }` for "no preview". */
export type PreviewAnswer =
  { readonly ok: true; readonly dataUrl: string } | { readonly ok: false };

/**
 * A thumbnail per id, asked for once when the id appears. At most {@link PREVIEW_CONCURRENCY}
 * requests run at a time, and an id removed while it waits is never asked for. An answer for an id
 * removed meanwhile, or after the screen is gone, is dropped, and a removed id's entry is dropped
 * too, so its data URL is not kept; adding the same id again asks again. `{ ok: false }`, a
 * rejection, or anything but a PNG data URL means no preview.
 *
 * `ids` are only the ones that can have a thumbnail; `load` may change between renders.
 */
export function usePreviewQueue(
  ids: readonly string[],
  load: (id: string) => Promise<PreviewAnswer>,
): Readonly<Record<string, PreviewState>> {
  const [previews, setPreviews] = useState<
    Readonly<Record<string, PreviewState>>
  >({});
  const asked = useRef(new Set<string>());
  const queue = useRef<string[]>([]);
  const running = useRef(0);
  const present = useRef(new Set<string>());
  const alive = useRef(true);
  const loader = useRef(load);
  loader.current = load;
  present.current = new Set(ids);
  // The effect runs when the set of ids changes, not on every render that builds a new array.
  const signature = JSON.stringify(ids);

  const pump = useRef(() => {});
  pump.current = () => {
    while (alive.current && running.current < PREVIEW_CONCURRENCY) {
      const id = queue.current.shift();
      if (id === undefined) return;
      running.current += 1;
      void Promise.resolve()
        .then(() => loader.current(id))
        .then((answer): PreviewState =>
          answer.ok && isPreviewUrl(answer.dataUrl)
            ? { phase: "ready", url: answer.dataUrl }
            : { phase: "none" },
        )
        .catch((): PreviewState => ({ phase: "none" }))
        .then((state) => {
          running.current -= 1;
          if (alive.current && present.current.has(id))
            setPreviews((previous) => ({ ...previous, [id]: state }));
          pump.current();
        });
    }
  };

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  useEffect(() => {
    // Removals first: forget the id, and drop it from the line if it has not been asked for yet.
    for (const id of [...asked.current])
      if (!present.current.has(id)) asked.current.delete(id);
    queue.current = queue.current.filter((id) => present.current.has(id));
    setPreviews((previous) => {
      const kept = Object.entries(previous).filter(([id]) =>
        present.current.has(id),
      );
      return kept.length === Object.keys(previous).length
        ? previous
        : Object.fromEntries(kept);
    });

    const added = [...present.current].filter((id) => !asked.current.has(id));
    if (added.length > 0) {
      for (const id of added) {
        asked.current.add(id);
        queue.current.push(id);
      }
      setPreviews((previous) => ({
        ...previous,
        ...Object.fromEntries(
          added.map((id) => [id, { phase: "loading" } as const]),
        ),
      }));
    }
    pump.current();
  }, [signature]);

  return previews;
}
