"use client";

import React, { useMemo, useState } from "react";
import type { PackOut } from "@gulp/api-client";
import { CardsView } from "@/components/cards/CardsView";
import { PackReport } from "./PackReport";
import { SourceContext, SourcePane, indexCaptions, type Target } from "./SourcePane";
import styles from "./ReaderToggle.module.css";

type CardsStatus = "generating" | "ready" | "failed" | null;

export function ReaderToggle({
  pack, snapshotId, cardsStatus, source, originUrl = null,
}: {
  pack: PackOut;
  snapshotId: string;
  cardsStatus: CardsStatus;
  source?: string | null;
  originUrl?: string | null;
}) {
  const [view, setView] = useState<"Pack" | "Compare" | "Cards">("Pack");
  const [target, setTarget] = useState<Target>({ page: 0, offset: 0, label: "" });
  const pages = useMemo(() => source?.split("\f") ?? [], [source]);
  const index = useMemo(() => indexCaptions(pages), [pages]);
  const comparing = view === "Compare";

  function open(t: Target) {
    setTarget({ ...t });
    setView("Compare");
  }

  return (
    <div data-compare={comparing}>
      <div className={styles.bar} role="group" aria-label="Reader view">
        {(["Pack", "Compare", "Cards"] as const).map((name) =>
          name === "Compare" && !source ? null : (
            <button key={name} type="button"
              className={styles.tab + (view === name ? " " + styles.active : "")}
              aria-pressed={view === name} onClick={() => setView(name)}>
              {name}
            </button>
          ),
        )}
      </div>
      {view === "Cards" ? (
        <div className={styles.main}>
          <CardsView snapshotId={snapshotId} initialCardsStatus={cardsStatus} />
        </div>
      ) : (
        <div className={comparing ? styles.comparing : undefined}>
          <div className={styles.main}>
            <SourceContext.Provider value={source ? { index, open } : null}>
              <PackReport pack={pack} />
            </SourceContext.Provider>
          </div>
          {comparing && <SourcePane key={target.page} snapshotId={snapshotId} pages={pages} originUrl={originUrl} target={target}
            open={open} close={() => setView("Pack")} />}
        </div>
      )}
    </div>
  );
}
