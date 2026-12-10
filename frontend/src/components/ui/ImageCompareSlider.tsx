import { useState } from "react";

interface ImageCompareSliderProps {
  originalUrl: string;
  processedUrl: string;
  alt: string;
}

export function ImageCompareSlider({
  originalUrl,
  processedUrl,
  alt,
}: ImageCompareSliderProps) {
  const [splitPct, setSplitPct] = useState(50);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          fontSize: 12,
          color: "var(--color-text-muted)",
          fontWeight: 600,
        }}
      >
        <span>Izquierda: Original</span>
        <span>Derecha: Optimizado</span>
      </div>

      <div
        style={{
          position: "relative",
          width: "100%",
          height: 240,
          overflow: "hidden",
          borderRadius: "var(--radius-md)",
          border: "1px solid var(--color-border)",
          background: "#f1f5f9",
        }}
      >
        <img
          src={processedUrl}
          alt={`${alt} optimizado`}
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
            objectFit: "contain",
          }}
        />
        <img
          src={originalUrl}
          alt={`${alt} original`}
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
            objectFit: "contain",
            clipPath: `inset(0 ${100 - splitPct}% 0 0)`,
          }}
        />
        <div
          aria-hidden="true"
          style={{
            position: "absolute",
            top: 0,
            bottom: 0,
            left: `${splitPct}%`,
            width: 2,
            background: "var(--color-primary)",
            boxShadow: "0 0 0 1px rgba(255,255,255,0.8)",
          }}
        />
      </div>

      <input
        type="range"
        min={0}
        max={100}
        value={splitPct}
        aria-label="Deslizar para comparar imagen original y optimizada"
        onChange={(e) => setSplitPct(Number(e.target.value))}
        style={{ width: "100%" }}
      />
    </div>
  );
}
