"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  DollarSign,
  TrendingDown,
  Zap,
  Clock,
  Percent,
} from "lucide-react";
import { DashboardLayout } from "@/components/dashboard-layout";
import { StatsCard } from "@/components/stats-card";
import { CostChart } from "@/components/charts/cost-chart";
import { ModelDistribution } from "@/components/charts/model-distribution";
import { LatencyChart } from "@/components/charts/latency-chart";
import { SystemStatus } from "@/components/system-status";
import { RequestsTable } from "@/components/requests-table";
import { formatCurrency, formatNumber, formatPercentage } from "@/lib/utils";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

interface Metrics {
  period_start: string;
  period_end: string;
  total_requests: number;
  total_cost_eur: number;
  total_savings_eur: number;
  savings_percentage: number;
  cache_hit_rate: number;
  avg_latency_ms: number;
  tier_distribution: Record<string, number>;
  complexity_distribution: Record<string, number>;
}

interface HealthStatus {
  status: "healthy" | "degraded" | "unhealthy";
  version: string;
  components: {
    database: { status: string };
    cache: { status: string; entries?: number };
    models: Record<string, { status: string; healthy_endpoints?: number }>;
  };
}

async function fetchMetrics(): Promise<Metrics> {
  const res = await fetch(`${API_BASE}/admin/metrics`);
  if (!res.ok) throw new Error("Failed to fetch metrics");
  return res.json();
}

async function fetchHealth(): Promise<HealthStatus> {
  const res = await fetch(`${API_BASE}/health`);
  if (!res.ok) throw new Error("Failed to fetch health");
  return res.json();
}

export default function DashboardPage() {
  const {
    data: metrics,
    isLoading: metricsLoading,
    refetch: refetchMetrics,
    isRefetching,
  } = useQuery({
    queryKey: ["metrics"],
    queryFn: fetchMetrics,
    retry: false,
  });

  const { data: health, isLoading: healthLoading } = useQuery({
    queryKey: ["health"],
    queryFn: fetchHealth,
    retry: false,
  });

  const handleRefresh = () => {
    refetchMetrics();
  };

  return (
    <DashboardLayout
      status={health?.status}
      onRefresh={handleRefresh}
      isRefreshing={isRefetching}
    >
      <div className="space-y-6">
        {/* Stats Cards */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <StatsCard
            title="Total Requests"
            value={metricsLoading ? "..." : formatNumber(metrics?.total_requests || 0)}
            icon={Activity}
            trend={{ value: "12%", positive: true }}
            description="Last 24 hours"
          />
          <StatsCard
            title="Total Cost"
            value={metricsLoading ? "..." : formatCurrency(metrics?.total_cost_eur || 0)}
            icon={DollarSign}
            description="Last 24 hours"
          />
          <StatsCard
            title="Cost Savings"
            value={
              metricsLoading
                ? "..."
                : `${((metrics?.savings_percentage || 0)).toFixed(1)}%`
            }
            icon={TrendingDown}
            trend={{
              value: formatCurrency(metrics?.total_savings_eur || 0),
              positive: true,
            }}
            description="vs. always using large model"
          />
          <StatsCard
            title="Avg Latency"
            value={
              metricsLoading
                ? "..."
                : `${(metrics?.avg_latency_ms || 0).toFixed(0)}ms`
            }
            icon={Zap}
            description="P50 response time"
          />
        </div>

        {/* Charts Row */}
        <div className="grid gap-6 lg:grid-cols-2">
          <CostChart />
          <ModelDistribution data={metrics?.tier_distribution} />
        </div>

        {/* Second Row */}
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="lg:col-span-2">
            <LatencyChart />
          </div>
          <SystemStatus
            database={{
              status: (health?.components?.database?.status as any) || "healthy",
              connectionPool: 45,
            }}
            cache={{
              status: (health?.components?.cache?.status as any) || "healthy",
              hitRate: metrics?.cache_hit_rate || 0,
              entries: health?.components?.cache?.entries || 0,
            }}
            models={
              health?.components?.models
                ? Object.fromEntries(
                    Object.entries(health.components.models).map(([key, val]) => [
                      key,
                      {
                        status: val.status as any,
                        healthyEndpoints: val.healthy_endpoints || 0,
                        totalEndpoints: val.healthy_endpoints || 0,
                      },
                    ])
                  )
                : undefined
            }
          />
        </div>

        {/* Requests Table */}
        <RequestsTable />
      </div>
    </DashboardLayout>
  );
}
