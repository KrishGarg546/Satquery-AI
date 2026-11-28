"use client";

import { Bar, BarChart, CartesianGrid, Cell, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { LandCoverClass } from "@/types";

const TIP = { contentStyle: { background: "#1A3040", border: "1px solid #27404F", borderRadius: 6, fontSize: 12 }, itemStyle: { color: "#DCE7ED" }, labelStyle: { color: "#DCE7ED" }, cursor: { fill: "#ffffff0d" } };

export function LandCoverChart({ classes }: { classes: LandCoverClass[] }) {
  const data = classes.filter((c) => c.percent >= 0.5).map((c) => ({ name: c.name, percent: Number(c.percent.toFixed(1)), color: c.color }));
  return (
    <div className="w-full">
      <div className="h-52 w-full" role="img" aria-label={`Approximate CLIP patch-label shares, not measured area: ${data.map((d) => `${d.name} ${d.percent}%`).join(", ")}`}>
        <ResponsiveContainer>
          <BarChart data={data} layout="vertical" margin={{ left: 8, right: 16, top: 4, bottom: 4 }}>
            <CartesianGrid stroke="#27404F" horizontal={false} />
            <XAxis type="number" unit="%" stroke="#8DA3B1" fontSize={11} domain={[0, "dataMax"]} />
            <YAxis type="category" dataKey="name" stroke="#8DA3B1" fontSize={11} width={88} />
            <Tooltip {...TIP} formatter={(v: number) => [`${v}% (approximate CLIP estimate)`, "Patch-label share"]} />
            <Bar dataKey="percent" radius={[0, 3, 3, 0]}>{data.map((d) => <Cell key={d.name} fill={d.color} />)}</Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <p className="text-xs text-mute">Approximate mapped shares from CLIP patch labels; not measured land-cover area.</p>
    </div>
  );
}

export function CompareChart({ rows }: { rows: { name: string; A: number; B: number }[] }) {
  return (
    <div className="h-60 w-full" role="img" aria-label={rows.map((r) => `${r.name}: A ${r.A}%, B ${r.B}%`).join("; ")}>
      <ResponsiveContainer>
        <BarChart data={rows} margin={{ left: 0, right: 12, top: 8, bottom: 4 }}>
          <CartesianGrid stroke="#27404F" vertical={false} />
          <XAxis dataKey="name" stroke="#8DA3B1" fontSize={12} />
          <YAxis unit="%" stroke="#8DA3B1" fontSize={11} />
          <Tooltip {...TIP} formatter={(v: number) => `${v}%`} />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          <Bar dataKey="A" name="Image A" fill="#78A86B" radius={[3, 3, 0, 0]} />
          <Bar dataKey="B" name="Image B" fill="#4F93C9" radius={[3, 3, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
