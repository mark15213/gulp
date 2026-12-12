"use client";

import React, { createContext, useContext, useEffect, useRef, useState } from "react";
import { pagePreviewUrl } from "@gulp/api-client";
import styles from "./SourcePane.module.css";

export type Target = { page: number; offset: number; label: string };
export const SourceContext = createContext<{
  index: Map<string, Target>;
  open: (target: Target) => void;
} | null>(null);

function key(label: string) {
  const match = /(table|表格?|figure|fig\.?|图)\s*(\d+)/i.exec(label);
  if (!match) return "";
  return (/^(table|表)/i.test(match[1] ?? "") ? "t" : "f") + match[2];
}

export function indexCaptions(pages: string[]) {
  const index = new Map<string, Target>();
  const seen = new Set<string>();
  pages.forEach((text, page) => {
    for (const match of text.matchAll(/^[ \t]*((?:table|fig(?:ure)?\.?|图|表)\s*\d+)\s*[:：.]/gim)) {
      const id = key(match[0]);
      if (seen.has(id)) index.delete(id);
      else index.set(id, { page, offset: match.index, label: match[0] });
      seen.add(id);
    }
  });
  return index;
}

export function CompareLink({ label }: { label: string }) {
  const source = useContext(SourceContext);
  const target = source?.index.get(key(label));
  if (!source || !target) return null;
  return (
    <button type="button" className={styles.link} onClick={() => source.open(target)}>
      Compare with source · p. {target.page + 1}
    </button>
  );
}

function originalPage(url: string | null, page: number) {
  if (!url || !/^https?:\/\//i.test(url)) return null;
  const pdf = url.replace(/#.*$/, "").replace(
    /^(https?:\/\/(?:(?:www|export)\.)?arxiv\.org)\/abs\//i, "$1/pdf/",
  );
  return pdf + "#page=" + (page + 1);
}

export function SourcePane({ pages, target, originUrl, snapshotId, open, close }: {
  snapshotId: string;
  pages: string[];
  target: Target;
  originUrl: string | null;
  open: (t: Target) => void;
  close: () => void;
}) {
  const { page, offset, label } = target;
  const body = pages[page] ?? "";
  const [image, setImage] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  const [zoom, setZoom] = useState(false);
  const url = originalPage(originUrl, page);
  const text = useRef<HTMLDivElement>(null);
  const highlight = useRef<HTMLElement>(null);
  useEffect(() => {
    const container = text.current;
    if (!container || image) return;
    const mark = highlight.current;
    container.scrollTop = mark ? mark.offsetTop - container.clientHeight * 0.45 : 0;
  }, [target, image]);

  return (
    <aside className={styles.pane} aria-label="Original paper">
      <div className={styles.bar}>
        <strong>Source</strong>
        <select aria-label="Source page" value={page}
          onChange={(e) => open({ page: Number(e.target.value), offset: 0, label: "" })}>
          {pages.map((_, i) => <option key={i} value={i}>p. {i + 1} / {pages.length}</option>)}
        </select>
        {label && !unavailable && <button className={styles.toggle} type="button"
          onClick={() => setImage((show) => !show)}>{image ? "Text" : "Page view"}</button>}
        {url && <a href={url} target="_blank" rel="noreferrer">PDF ↗</a>}
        <button type="button" onClick={close} aria-label="Close source">×</button>
      </div>
      {image && label && !unavailable ? (
        <div className={styles.scan}>
          <button type="button" onClick={() => setZoom((z) => !z)}
            aria-label="Zoom original page" aria-pressed={zoom}>
            <img src={pagePreviewUrl(snapshotId, page + 1)} alt={"Original page " + (page + 1)}
              onError={() => { setUnavailable(true); setImage(false); }} />
          </button>
        </div>
      ) : (
      <div ref={text} className={styles.text} tabIndex={0}>
        {unavailable && <p>Preview unavailable. Use the PDF link to check the layout.</p>}
        {body.slice(0, offset)}
        {label && <mark ref={highlight}>{label}</mark>}
        {body.slice(offset + label.length) || (!body && "No text on this page. Open the PDF to see it.")}
      </div>
      )}
    </aside>
  );
}
