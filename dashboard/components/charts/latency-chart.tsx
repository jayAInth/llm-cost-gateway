"use client";

import {
  Bar,
  BarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  CartesianGrid,
} from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

interface LatencyChartProps {
  data?: Array<{
    time: string;
    p50: number;
    p95: number;
    p99: number;
  }>;
}

const defaultData = [
  { time: "00:00", p50: 120, p95: 280, p99: 450 },
  { time: "04:00", p50: 95, p95: 220, p99: 380 },
  { time: "08:00", p50: 145, p95: 340, p99: 520 },
  { time: "12:00", p50: 180, p95: 420, p99: 680 },
  { time: "16:00", p50: 165, p95: 380, p99: 590 },
  { time: "20:00", p50: 135, p95: 310, p99: 480 },
  { time: "24:00", p50: 105, p95: 250, p99: 410 },
];

export function LatencyChart({ data = defaultData }: LatencyChartProps) {
  return (
    <Card>
      <CardHeader className="pb-4">
        <CardTitle className="text-base font-medium">Response Latency</CardTitle>
      </CardHeader>
      <CardContent className="pb-4">
        <div className="h-[300px]">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={data}
              margin={{ top: 10, right: 10, left: 0, bottom: 0 }}
            >
              <CartesianGrid
                strokeDasharray="3 3"
                stroke="hsl(var(--border))"
                vertical={false}
              />
              <XAxis
                dataKey="time"
                stroke="hsl(var(--muted-foreground))"
                fontSize={12}
                tickLine={false}
                axisLine={false}
              />
              <YAxis
                stroke="hsl(var(--muted-foreground))"
                fontSize={12}
                tickLine={false}
                axisLine={false}
                tickFormatter={(value) => `${value}ms`}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: "hsl(var(--popover))",
                  border: "1px solid hsl(var(--border))",
                  borderRadius: "8px",
                  color: "hsl(var(--popover-foreground))",
                }}
                formatter={(value: number) => [`${value}ms`, ""]}
              />
              <Bar
                dataKey="p50"
                fill="hsl(var(--success))"
                radius={[4, 4, 0, 0]}
                name="P50"
              />
              <Bar
                dataKey="p95"
                fill="hsl(var(--warning))"
                radius={[4, 4, 0, 0]}
                name="P95"
              />
              <Bar
                dataKey="p99"
                fill="hsl(var(--destructive))"
                radius={[4, 4, 0, 0]}
                name="P99"
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <div className="mt-4 flex items-center justify-center gap-6 text-sm">
          <div className="flex items-center gap-2">
            <div className="h-3 w-3 rounded-full bg-success" />
            <span className="text-muted-foreground">P50</span>
          </div>
          <div className="flex items-center gap-2">
            <div className="h-3 w-3 rounded-full bg-warning" />
            <span className="text-muted-foreground">P95</span>
          </div>
          <div className="flex items-center gap-2">
            <div className="h-3 w-3 rounded-full bg-destructive" />
            <span className="text-muted-foreground">P99</span>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
