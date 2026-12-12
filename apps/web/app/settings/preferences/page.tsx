"use client";

import React, { useState } from "react";
import { setStudyLanguage, type UserPublic } from "@gulp/api-client";
import { useAuth } from "@/lib/auth";
import styles from "@/components/settings/SettingsHome.module.css";

export default function Preferences() {
  const { user, setUser } = useAuth();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function change(locale: UserPublic["locale"]) {
    setBusy(true);
    setMessage("");
    try {
      setUser(await setStudyLanguage(locale));
      setMessage(locale === "zh" ? "已保存。新生成的学习稿和卡片将使用中文。" : "Saved.");
    } catch {
      setMessage("Could not save language. Please retry.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={styles.root}>
      <h1 className={styles.title}>Preferences</h1>
      <label className={styles.card}>
        <span className={styles.cardTitle}>Study language · 学习语言</span>
        <span className={styles.cardDescription}>Applies to newly generated reports and cards. Existing content stays as written.</span>
        <select value={user?.locale ?? "en"} disabled={!user || busy}
          onChange={(event) => void change(event.target.value === "zh" ? "zh" : "en")}>
          <option value="en">English</option>
          <option value="zh">简体中文</option>
        </select>
      </label>
      <p role="status">{message}</p>
    </div>
  );
}
