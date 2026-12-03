import { useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Table, formatTime } from "./ui";

/** A service's colour is fixed by its identity, so it never changes between charts or filters. */
export const SERVICE_COLOURS: Record<string, string> = {
  storefront: "var(--series-1)",
  inventory: "var(--series-2)",
  payment: "var(--series-3)",
};

const SERVICES = Object.keys(SERVICE_COLOURS);

type Point = { time: number } & Record<string, number | null>;

function clock(seconds: number): string {
  return new Date(seconds * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

export function TimeChart({ points, format, height = 220 }: { points: Point[]; format: (value: number) => string; height?: number }) {
  const [asTable, setAsTable] = useState(false);
  const present = SERVICES.filter((service) => points.some((point) => point[service] !== undefined));
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <ul className="flex flex-wrap gap-3 text-xs text-ink2" aria-label="Legend">
          {present.map((service) => (
            <li key={service} className="flex items-center gap-1.5">
              <span className="inline-block h-0.5 w-3.5 rounded" style={{ background: SERVICE_COLOURS[service] }} aria-hidden />
              {service}
            </li>
          ))}
        </ul>
        <button type="button" onClick={() => setAsTable(!asTable)} className="text-xs text-ink2 underline-offset-2 hover:underline">
          {asTable ? "Show chart" : "Show table"}
        </button>
      </div>
      {asTable ? (
        <div className="max-h-56 overflow-y-auto">
          <Table headers={["Time", ...present]}>
            {points.slice(-30).reverse().map((point) => (
              <tr key={point.time}>
                <td className="tabular">{formatTime(point.time)}</td>
                {present.map((service) => (
                  <td key={service} className="tabular">{point[service] == null ? "—" : format(point[service] as number)}</td>
                ))}
              </tr>
            ))}
          </Table>
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={height}>
          <LineChart data={points} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="var(--grid)" vertical={false} />
            <XAxis dataKey="time" tickFormatter={clock} stroke="var(--axis)" tick={{ fill: "var(--muted)", fontSize: 11 }} minTickGap={48} tickLine={false} />
            <YAxis tickFormatter={format} stroke="var(--axis)" tick={{ fill: "var(--muted)", fontSize: 11 }} width={56} tickLine={false} axisLine={false} />
            <Tooltip
              cursor={{ stroke: "var(--axis)" }}
              labelFormatter={(value) => formatTime(value as number)}
              formatter={(value, name) => [format(Number(value)), name]}
              contentStyle={{ background: "var(--surface)", border: "1px solid var(--line)", borderRadius: 6, fontSize: 12, color: "var(--ink)" }}
            />
            {present.map((service) => (
              <Line key={service} dataKey={service} stroke={SERVICE_COLOURS[service]} strokeWidth={2} dot={false} activeDot={{ r: 4 }} isAnimationActive={false} connectNulls={false} />
            ))}
          </LineChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}
