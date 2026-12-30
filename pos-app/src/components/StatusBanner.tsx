import React from "react";
import { AlertTriangle, CheckCircle2 } from "lucide-react";

const FAILED = "\u26a0 ";

/** Marks a message as "this did not happen", so it is never shown as a success. */
export const failed = (text: string) => FAILED + text;

export function StatusBanner({ text }: { text: string | null }) {
  if (!text) return null;
  const isFailure = text.startsWith(FAILED);
  return (
    <div className={`banner ${isFailure ? "banner-danger" : "banner-success"}`} role={isFailure ? "alert" : "status"}>
      <span className="banner-content">
        {isFailure ? <AlertTriangle size={16} /> : <CheckCircle2 size={16} />} {isFailure ? text.slice(FAILED.length) : text}
      </span>
    </div>
  );
}
