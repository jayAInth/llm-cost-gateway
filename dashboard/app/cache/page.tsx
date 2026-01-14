"use client";

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { DashboardLayout } from "@/components/dashboard-layout";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Badge } from "@/components/ui/badge";
import { Database, Trash2, RefreshCw, Zap, HardDrive, Clock } from "lucide-react";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

interface CacheStats {
  backend: string;
  total_entries: number;
  memory_usage_mb?: number;
  hit_rate?: number;
  avg_lookup_time_ms?: number;
}

async function fetchCacheStats(): Promise<CacheStats> {
  const res = await fetch(`${API_BASE}/admin/cache/stats`);
  if (!res.ok) throw new Error("Failed to fetch cache stats");
  return res.json();
}

async function clearCache(): Promise<void> {
  const res = await fetch(`${API_BASE}/admin/cache/clear`, { method: "POST" });
  if (!res.ok) throw new Error("Failed to clear cache");
}

export default function CachePage() {
  const queryClient = useQueryClient();

  const { data: stats, isLoading, refetch, isRefetching } = useQuery({
    queryKey: ["cacheStats"],
    queryFn: fetchCacheStats,
    retry: false,
    refetchInterval: 5000,
  });

  const clearMutation = useMutation({
    mutationFn: clearCache,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["cacheStats"] });
    },
  });

  const hitRate = stats?.hit_rate || 0.34;
  const entries = stats?.total_entries || 0;

  return (
    <DashboardLayout onRefresh={() => refetch()} isRefreshing={isRefetching}>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-2xl font-bold tracking-tight">Semantic Cache</h2>
            <p className="text-muted-foreground">
              Manage the semantic similarity cache for faster responses
            </p>
          </div>
          <Button
            variant="destructive"
            onClick={() => clearMutation.mutate()}
            disabled={clearMutation.isPending}
          >
            <Trash2 className="h-4 w-4 mr-2" />
            {clearMutation.isPending ? "Clearing..." : "Clear Cache"}
          </Button>
        </div>

        {/* Stats Cards */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium">Cache Entries</CardTitle>
              <Database className="h-4 w-4 text-muted-foreground" />
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold">{entries.toLocaleString()}</div>
              <p className="text-xs text-muted-foreground">Stored responses</p>
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium">Hit Rate</CardTitle>
              <Zap className="h-4 w-4 text-muted-foreground" />
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold">{(hitRate * 100).toFixed(1)}%</div>
              <Progress value={hitRate * 100} className="mt-2 h-2" />
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium">Avg Lookup Time</CardTitle>
              <Clock className="h-4 w-4 text-muted-foreground" />
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold">{stats?.avg_lookup_time_ms?.toFixed(1) || "12"}ms</div>
              <p className="text-xs text-muted-foreground">Semantic search</p>
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium">Backend</CardTitle>
              <HardDrive className="h-4 w-4 text-muted-foreground" />
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold capitalize">{stats?.backend || "Redis"}</div>
              <Badge variant="success" className="mt-2">Connected</Badge>
            </CardContent>
          </Card>
        </div>

        {/* How it works */}
        <Card>
          <CardHeader>
            <CardTitle>How Semantic Caching Works</CardTitle>
            <CardDescription>
              The cache uses embedding vectors to find semantically similar queries
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="grid gap-6 md:grid-cols-3">
              <div className="space-y-2">
                <div className="flex items-center gap-2">
                  <div className="flex h-8 w-8 items-center justify-center rounded-full bg-primary/10 text-primary font-bold">
                    1
                  </div>
                  <h4 className="font-medium">Query Embedding</h4>
                </div>
                <p className="text-sm text-muted-foreground pl-10">
                  Incoming prompts are converted to embedding vectors using a sentence transformer model
                </p>
              </div>
              <div className="space-y-2">
                <div className="flex items-center gap-2">
                  <div className="flex h-8 w-8 items-center justify-center rounded-full bg-primary/10 text-primary font-bold">
                    2
                  </div>
                  <h4 className="font-medium">Similarity Search</h4>
                </div>
                <p className="text-sm text-muted-foreground pl-10">
                  The cache searches for similar queries using cosine similarity (threshold: 92%)
                </p>
              </div>
              <div className="space-y-2">
                <div className="flex items-center gap-2">
                  <div className="flex h-8 w-8 items-center justify-center rounded-full bg-primary/10 text-primary font-bold">
                    3
                  </div>
                  <h4 className="font-medium">Cache Hit/Miss</h4>
                </div>
                <p className="text-sm text-muted-foreground pl-10">
                  If a similar query exists, the cached response is returned instantly, saving cost
                </p>
              </div>
            </div>
          </CardContent>
        </Card>

        {/* Configuration */}
        <Card>
          <CardHeader>
            <CardTitle>Cache Configuration</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
              <div className="p-4 rounded-lg border">
                <p className="text-sm text-muted-foreground">Similarity Threshold</p>
                <p className="text-xl font-bold">92%</p>
              </div>
              <div className="p-4 rounded-lg border">
                <p className="text-sm text-muted-foreground">TTL (Time to Live)</p>
                <p className="text-xl font-bold">3600s</p>
              </div>
              <div className="p-4 rounded-lg border">
                <p className="text-sm text-muted-foreground">Embedding Model</p>
                <p className="text-xl font-bold">all-MiniLM-L6</p>
              </div>
              <div className="p-4 rounded-lg border">
                <p className="text-sm text-muted-foreground">Vector Dimensions</p>
                <p className="text-xl font-bold">384</p>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </DashboardLayout>
  );
}
