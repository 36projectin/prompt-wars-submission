"use client";

interface SparklineProps {
  values: (number | null)[];
  labels?: string[];
  color?: string;
  height?: number;
  width?: number;
  highlightIndex?: number | null;
  gapIndices?: number[];
  zeroBaseline?: boolean;
  suffix?: string;
  prefix?: string;
  onSelectIndex?: (index: number) => void;
}

export function Sparkline({
  values,
  labels,
  color = "#1a1917",
  height = 44,
  width = 220,
  highlightIndex = null,
  gapIndices = [],
  zeroBaseline = false,
  prefix = "",
  suffix = "",
  onSelectIndex,
}: SparklineProps) {
  const validNums = values.filter((v): v is number => v !== null && !Number.isNaN(v));
  if (validNums.length === 0) {
    return (
      <div className="flex h-11 items-center justify-center rounded border border-dashed border-rule text-xs text-muted">
        No data
      </div>
    );
  }

  const padX = 8;
  const padY = 6;
  const innerW = width - padX * 2;
  const innerH = height - padY * 2;

  const rawMin = Math.min(...validNums, zeroBaseline ? 0 : Math.min(...validNums));
  const rawMax = Math.max(...validNums, zeroBaseline ? 0 : Math.max(...validNums));
  const span = rawMax - rawMin || 1;

  const toX = (i: number) =>
    values.length <= 1 ? width / 2 : padX + (i / (values.length - 1)) * innerW;
  const toY = (v: number) => padY + innerH - ((v - rawMin) / span) * innerH;

  // Build contiguous path segments skipping null values (so gaps truly break the line!)
  const segments: string[] = [];
  let curSeg = "";
  values.forEach((v, i) => {
    if (v === null) {
      if (curSeg) {
        segments.push(curSeg);
        curSeg = "";
      }
      return;
    }
    const x = toX(i).toFixed(1);
    const y = toY(v).toFixed(1);
    curSeg += curSeg ? ` L ${x} ${y}` : `M ${x} ${y}`;
  });
  if (curSeg) segments.push(curSeg);

  const zeroY = rawMin <= 0 && rawMax >= 0 ? toY(0) : null;
  const colW = values.length > 0 ? innerW / values.length : innerW;

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="w-full overflow-visible"
      style={{ height }}
      role="img"
    >
      {/* Gap shaded columns */}
      {gapIndices.map((gi) => (
        <rect
          key={`gap-${gi}`}
          x={Math.max(0, toX(gi) - colW / 2)}
          y={0}
          width={colW}
          height={height}
          fill="rgba(220, 38, 38, 0.10)"
          rx={2}
        />
      ))}

      {/* Zero baseline if spanning negative & positive */}
      {zeroY !== null && (
        <line
          x1={padX}
          y1={zeroY}
          x2={width - padX}
          y2={zeroY}
          stroke="#d6d3d1"
          strokeDasharray="3 3"
          strokeWidth={1}
        />
      )}

      {/* Line segments */}
      {segments.map((d, i) => (
        <path
          key={`seg-${i}`}
          d={d}
          fill="none"
          stroke={color}
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ))}

      {/* Points + hover hit targets */}
      {values.map((v, i) => {
        if (v === null) return null;
        const cx = toX(i);
        const cy = toY(v);
        const isHi = highlightIndex === i;
        const label = labels?.[i] ? `${labels[i]}: ` : "";
        return (
          <g
            key={`pt-${i}`}
            className={onSelectIndex ? "cursor-pointer" : undefined}
            onClick={() => onSelectIndex?.(i)}
          >
            <title>{`${label}${prefix}${v}${suffix}`}</title>
            <circle
              cx={cx}
              cy={cy}
              r={isHi ? 4.2 : 2.3}
              fill={isHi ? color : "#ffffff"}
              stroke={color}
              strokeWidth={isHi ? 2 : 1.5}
            />
            <rect
              x={cx - Math.max(8, colW / 2)}
              y={0}
              width={Math.max(16, colW)}
              height={height}
              fill="transparent"
            />
          </g>
        );
      })}
    </svg>
  );
}
