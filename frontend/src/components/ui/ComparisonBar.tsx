import { formatBytes } from "../../utils/format";

interface ComparisonBarProps {
  originalBytes: number;
  finalBytes: number;
  labelOriginal?: string;
  labelFinal?: string;
}

export function ComparisonBar({
  originalBytes,
  finalBytes,
  labelOriginal = "Volumen original",
  labelFinal = "Volumen final",
}: ComparisonBarProps) {
  const safeOrig = Math.max(0, originalBytes);
  const safeFinal = Math.max(0, finalBytes);
  const finalPct = safeOrig > 0 ? Math.min(100, Math.round((safeFinal / safeOrig) * 100)) : 0;

  return (
    <div className="comparison-stack">
      <div className="comparison-row">
        <div className="comparison-labels">
          <span>{labelOriginal}</span>
          <strong className="mono">{formatBytes(safeOrig)}</strong>
        </div>
        <div className="progress-track" aria-hidden="true">
          <div className="progress-fill" style={{ width: safeOrig > 0 ? "100%" : "0%" }} />
        </div>
      </div>

      <div className="comparison-row">
        <div className="comparison-labels">
          <span>{labelFinal}</span>
          <strong className="mono">{formatBytes(safeFinal)}</strong>
        </div>
        <div className="progress-track" aria-hidden="true">
          <div
            className="progress-fill progress-fill-success"
            style={{ width: `${finalPct}%` }}
          />
        </div>
      </div>
    </div>
  );
}
