"use client";

import { useQuery } from "@tanstack/react-query";
import { DashboardLayout } from "@/components/dashboard-layout";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { Server, Cpu, Zap, DollarSign, Activity } from "lucide-react";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

interface ModelStatus {
  tier_health: Record<string, any>;
  model_pool: Record<string, {
    total_endpoints: number;
    healthy_endpoints: number;
    model_name: string;
  }>;
}

async function fetchModelStatus(): Promise<ModelStatus> {
  const res = await fetch(`${API_BASE}/admin/overrides`);
  if (!res.ok) throw new Error("Failed to fetch model status");
  return res.json();
}

const tierConfig = {
  small: {
    icon: Zap,
    color: "text-green-500",
    bgColor: "bg-green-500/10",
    description: "Fast, cost-effective for simple queries",
    costInput: "€0.0015/1K",
    costOutput: "€0.002/1K",
  },
  medium: {
    icon: Cpu,
    color: "text-yellow-500",
    bgColor: "bg-yellow-500/10",
    description: "Balanced performance for moderate complexity",
    costInput: "€0.006/1K",
    costOutput: "€0.008/1K",
  },
  large: {
    icon: Server,
    color: "text-blue-500",
    bgColor: "bg-blue-500/10",
    description: "Maximum capability for complex tasks",
    costInput: "€0.020/1K",
    costOutput: "€0.025/1K",
  },
};

export default function ModelsPage() {
  const { data, isLoading, refetch, isRefetching } = useQuery({
    queryKey: ["modelStatus"],
    queryFn: fetchModelStatus,
    retry: false,
    refetchInterval: 10000,
  });

  return (
    <DashboardLayout onRefresh={() => refetch()} isRefreshing={isRefetching}>
      <div className="space-y-6">
        <div>
          <h2 className="text-2xl font-bold tracking-tight">Model Tiers</h2>
          <p className="text-muted-foreground">
            Monitor and manage your LLM model endpoints
          </p>
        </div>

        {/* Model Tier Cards */}
        <div className="grid gap-6 md:grid-cols-3">
          {(["small", "medium", "large"] as const).map((tier) => {
            const config = tierConfig[tier];
            const Icon = config.icon;
            const poolData = data?.model_pool?.[tier];
            const healthy = poolData?.healthy_endpoints || 0;
            const total = poolData?.total_endpoints || 1;
            const healthPercent = (healthy / total) * 100;

            return (
              <Card key={tier} className="relative overflow-hidden">
                <div className={`absolute top-0 right-0 w-32 h-32 -mr-8 -mt-8 rounded-full ${config.bgColor} opacity-50`} />
                <CardHeader>
                  <div className="flex items-center justify-between">
                    <div className={`p-2 rounded-lg ${config.bgColor}`}>
                      <Icon className={`h-6 w-6 ${config.color}`} />
                    </div>
                    <Badge
                      variant={healthy > 0 ? "success" : "destructive"}
                    >
                      {healthy > 0 ? "Online" : "Offline"}
                    </Badge>
                  </div>
                  <CardTitle className="capitalize">{tier} Tier</CardTitle>
                  <CardDescription>{config.description}</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div>
                    <div className="flex justify-between text-sm mb-2">
                      <span className="text-muted-foreground">Endpoint Health</span>
                      <span className="font-medium">{healthy}/{total}</span>
                    </div>
                    <Progress value={healthPercent} className="h-2" />
                  </div>

                  <div className="grid grid-cols-2 gap-4 pt-2">
                    <div>
                      <p className="text-xs text-muted-foreground">Input Cost</p>
                      <p className="font-medium">{config.costInput}</p>
                    </div>
                    <div>
                      <p className="text-xs text-muted-foreground">Output Cost</p>
                      <p className="font-medium">{config.costOutput}</p>
                    </div>
                  </div>

                  {poolData?.model_name && (
                    <div className="pt-2 border-t">
                      <p className="text-xs text-muted-foreground">Model</p>
                      <p className="font-mono text-xs truncate">{poolData.model_name}</p>
                    </div>
                  )}
                </CardContent>
              </Card>
            );
          })}
        </div>

        {/* Routing Configuration */}
        <Card>
          <CardHeader>
            <CardTitle>Routing Configuration</CardTitle>
            <CardDescription>
              How requests are routed to different model tiers
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="grid gap-4 md:grid-cols-3">
              <div className="p-4 rounded-lg border">
                <h4 className="font-medium mb-2">Simple Queries</h4>
                <p className="text-sm text-muted-foreground mb-2">
                  Factual questions, translations, simple formatting
                </p>
                <Badge variant="success">→ Small Tier</Badge>
              </div>
              <div className="p-4 rounded-lg border">
                <h4 className="font-medium mb-2">Moderate Queries</h4>
                <p className="text-sm text-muted-foreground mb-2">
                  Summaries, explanations, code review
                </p>
                <Badge variant="warning">→ Medium Tier</Badge>
              </div>
              <div className="p-4 rounded-lg border">
                <h4 className="font-medium mb-2">Complex Queries</h4>
                <p className="text-sm text-muted-foreground mb-2">
                  Analysis, creative writing, complex reasoning
                </p>
                <Badge variant="default">→ Large Tier</Badge>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </DashboardLayout>
  );
}
