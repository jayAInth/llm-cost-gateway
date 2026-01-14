"use client";

import { useQuery } from "@tanstack/react-query";
import { DashboardLayout } from "@/components/dashboard-layout";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { CostChart } from "@/components/charts/cost-chart";
import { ModelDistribution } from "@/components/charts/model-distribution";
import { DollarSign, TrendingDown, PiggyBank, Calculator } from "lucide-react";
import { formatCurrency } from "@/lib/utils";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

interface Metrics {
  total_requests: number;
  total_cost_eur: number;
  total_savings_eur: number;
  savings_percentage: number;
  tier_distribution: Record<string, number>;
}

async function fetchMetrics(): Promise<Metrics> {
  const res = await fetch(`${API_BASE}/admin/metrics`);
  if (!res.ok) throw new Error("Failed to fetch metrics");
  return res.json();
}

export default function CostsPage() {
  const { data: metrics, isLoading, refetch, isRefetching } = useQuery({
    queryKey: ["metrics"],
    queryFn: fetchMetrics,
    retry: false,
  });

  const totalCost = metrics?.total_cost_eur || 0;
  const totalSavings = metrics?.total_savings_eur || 0;
  const savingsPercent = metrics?.savings_percentage || 0;
  const hypotheticalCost = totalCost + totalSavings;

  return (
    <DashboardLayout onRefresh={() => refetch()} isRefreshing={isRefetching}>
      <div className="space-y-6">
        <div>
          <h2 className="text-2xl font-bold tracking-tight">Cost Analysis</h2>
          <p className="text-muted-foreground">
            Track spending and savings from intelligent routing
          </p>
        </div>

        {/* Cost Overview Cards */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium">Actual Cost</CardTitle>
              <DollarSign className="h-4 w-4 text-muted-foreground" />
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold">{formatCurrency(totalCost)}</div>
              <p className="text-xs text-muted-foreground">With smart routing</p>
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium">Without Routing</CardTitle>
              <Calculator className="h-4 w-4 text-muted-foreground" />
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold text-muted-foreground">
                {formatCurrency(hypotheticalCost)}
              </div>
              <p className="text-xs text-muted-foreground">If always using large model</p>
            </CardContent>
          </Card>
          <Card className="bg-success/5 border-success/20">
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium">Total Savings</CardTitle>
              <PiggyBank className="h-4 w-4 text-success" />
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold text-success">
                {formatCurrency(totalSavings)}
              </div>
              <p className="text-xs text-muted-foreground">Money saved</p>
            </CardContent>
          </Card>
          <Card className="bg-success/5 border-success/20">
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium">Savings Rate</CardTitle>
              <TrendingDown className="h-4 w-4 text-success" />
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold text-success">
                {savingsPercent.toFixed(1)}%
              </div>
              <p className="text-xs text-muted-foreground">Cost reduction</p>
            </CardContent>
          </Card>
        </div>

        {/* Charts */}
        <div className="grid gap-6 lg:grid-cols-2">
          <CostChart />
          <ModelDistribution data={metrics?.tier_distribution} />
        </div>

        {/* Cost Breakdown */}
        <Card>
          <CardHeader>
            <CardTitle>Cost Breakdown by Tier</CardTitle>
            <CardDescription>
              How costs are distributed across model tiers
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="space-y-4">
              {[
                { tier: "Small", percent: 15, cost: totalCost * 0.15, color: "bg-green-500" },
                { tier: "Medium", percent: 35, cost: totalCost * 0.35, color: "bg-yellow-500" },
                { tier: "Large", percent: 50, cost: totalCost * 0.50, color: "bg-blue-500" },
              ].map((item) => (
                <div key={item.tier} className="space-y-2">
                  <div className="flex items-center justify-between text-sm">
                    <span className="font-medium">{item.tier} Tier</span>
                    <span className="text-muted-foreground">
                      {formatCurrency(item.cost)} ({item.percent}%)
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-muted overflow-hidden">
                    <div
                      className={`h-full ${item.color} transition-all`}
                      style={{ width: `${item.percent}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        {/* Pricing Reference */}
        <Card>
          <CardHeader>
            <CardTitle>Pricing Reference</CardTitle>
            <CardDescription>
              Cost per 1,000 tokens for each model tier
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="grid gap-4 md:grid-cols-3">
              <div className="p-4 rounded-lg border border-green-500/20 bg-green-500/5">
                <h4 className="font-medium text-green-600 dark:text-green-400">Small Tier</h4>
                <div className="mt-2 space-y-1">
                  <p className="text-sm">Input: <span className="font-bold">€0.0015/1K</span></p>
                  <p className="text-sm">Output: <span className="font-bold">€0.002/1K</span></p>
                </div>
              </div>
              <div className="p-4 rounded-lg border border-yellow-500/20 bg-yellow-500/5">
                <h4 className="font-medium text-yellow-600 dark:text-yellow-400">Medium Tier</h4>
                <div className="mt-2 space-y-1">
                  <p className="text-sm">Input: <span className="font-bold">€0.006/1K</span></p>
                  <p className="text-sm">Output: <span className="font-bold">€0.008/1K</span></p>
                </div>
              </div>
              <div className="p-4 rounded-lg border border-blue-500/20 bg-blue-500/5">
                <h4 className="font-medium text-blue-600 dark:text-blue-400">Large Tier</h4>
                <div className="mt-2 space-y-1">
                  <p className="text-sm">Input: <span className="font-bold">€0.020/1K</span></p>
                  <p className="text-sm">Output: <span className="font-bold">€0.025/1K</span></p>
                </div>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </DashboardLayout>
  );
}
