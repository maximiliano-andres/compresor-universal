import { useState } from "react";

interface BrandLogoProps {
  size?: number;
  className?: string;
}

const CANDIDATES = ["/img/max_andres_head_256.webp", "/logo.svg"] as const;

/**
 * Muestra el logo corporativo desde `frontend/public/img/max_andres_head_256.webp`.
 */
export function BrandLogo({ size = 36, className }: BrandLogoProps) {
  const [idx, setIdx] = useState(0);

  if (idx >= CANDIDATES.length) {
    return (
      <div
        className={className ?? "brand-mark"}
        style={{ width: size, height: size, fontSize: Math.round(size * 0.4) }}
        aria-hidden="true"
      >
        CD
      </div>
    );
  }

  return (
    <img
      src={CANDIDATES[idx]}
      alt="Logo Compresor Documental Pro"
      width={size}
      height={size}
      className={className}
      style={{
        width: size,
        height: size,
        borderRadius: Math.max(10, Math.round(size * 0.24)),
        objectFit: "cover",
        flexShrink: 0,
        display: "block",
      }}
      onError={() => setIdx((prev) => prev + 1)}
    />
  );
}
