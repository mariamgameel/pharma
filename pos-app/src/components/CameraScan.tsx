import React, { useEffect, useRef, useState } from "react";
import { Language } from "../types/pharmacy";
import { translator } from "./officeKit";

type Detector = { detect: (source: HTMLVideoElement) => Promise<{ rawValue: string }[]> };
const maker = () => (window as unknown as { BarcodeDetector?: new (o: { formats: string[] }) => Detector }).BarcodeDetector;
/** Chrome and Edge on Android and macOS can read barcodes; elsewhere a scanner or typing is used. */
export const canScanWithCamera = () => typeof window !== "undefined" && Boolean(maker()) && Boolean(navigator.mediaDevices?.getUserMedia);

/** Reads one barcode or GS1 DataMatrix with the device's camera (POS-01). */
export function CameraScan({ lang, onCode, onClose }: { lang: Language; onCode: (code: string) => void; onClose: () => void }) {
  const t = translator(lang);
  const video = useRef<HTMLVideoElement>(null);
  const found = useRef(onCode);
  found.current = onCode;
  const [error, setError] = useState("");
  useEffect(() => {
    let stopped = false;
    let stream: MediaStream | undefined;
    let timer: number | undefined;
    const stop = () => stream?.getTracks().forEach((track) => track.stop());
    void (async () => {
      try {
        const got = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
        stream = got;
        if (stopped || !video.current) return stop();
        video.current.srcObject = got;
        await video.current.play();
        const detector = new (maker()!)({ formats: ["ean_13", "ean_8", "upc_a", "code_128", "data_matrix", "qr_code"] });
        const look = async () => {
          if (stopped || !video.current) return;
          const [code] = await detector.detect(video.current).catch(() => []);
          if (stopped) return;
          if (code?.rawValue) found.current(code.rawValue);
          else timer = window.setTimeout(() => void look(), 200);
        };
        void look();
      } catch {
        if (!stopped) setError(t("تعذر فتح الكاميرا. اسمح باستخدامها في المتصفح.", "The camera can't be opened. Allow it in the browser.", "Kamera nicht verfügbar. Im Browser erlauben."));
      }
    })();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      stop();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <div className="overlay-backdrop" role="dialog" aria-modal="true" aria-label={t("مسح بالكاميرا", "Scan with camera", "Mit Kamera scannen")}>
      <div className="dialog-card stack-md">
        {error ? <div className="banner banner-danger" role="alert">{error}</div> : <video ref={video} muted playsInline style={{ width: "100%", borderRadius: 12 }} />}
        <button type="button" className="btn-surface" onClick={onClose}>{t("إغلاق", "Close", "Schließen")}</button>
      </div>
    </div>
  );
}
