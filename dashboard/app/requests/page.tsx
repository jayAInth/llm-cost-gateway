"use client";

import { useQuery } from "@tanstack/react-query";
import { DashboardLayout } from "@/components/dashboard-layout";
import { RequestsTable } from "@/components/requests-table";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Activity, Clock, CheckCircle, XCircle } from "lucide-react";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

interface RequestLog {
  id: string;
  request_id: string;
  created_at: string;
  complexity: string;
  assigned_tier: string;
  status: string;
  cache_hit: boolean;
  cost_eur: number;
  total_latency_ms: number;
}

async function fetchRequests(): Promise<{ requests: RequestLog[]; count: number }> {
  const res = await fetch(`${API_BASE}/admin/requests?limit=100`);
  if (!res.ok) throw new Error("Failed to fetch requests");
  return res.json();
}

export default function RequestsPage() {
  const { data, isLoading, refetch, isRefetching } = useQuery({
    queryKey: ["requests"],
    queryFn: fetchRequests,
    retry: false,
  });

  const requests = data?.requests || [];
  const completed = requests.filter((r) => r.status === "completed").length;
  const failed = requests.filter((r) => r.status === "failed").length;
  const cached = requests.filter((r) => r.cache_hit).length;

  return (
    <DashboardLayout onRefresh={() => refetch()} isRefreshing={isRefetching}>
      <div className="space-y-6">
        <div>
          <h2 className="text-2xl font-bold tracking-tight">Requests</h2>
          <p className="text-muted-foreground">
            View and analyze all inference requests
          </p>
        </div>

        {/* Stats */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium">Total Requests</CardTitle>
              <Activity className="h-4 w-4 text-muted-foreground" />
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold">{requests.length}</div>
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium">Completed</CardTitle>
              <CheckCircle className="h-4 w-4 text-success" />
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold text-success">{completed}</div>
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium">Failed</CardTitle>
              <XCircle className="h-4 w-4 text-destructive" />
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold text-destructive">{failed}</div>
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium">Cache Hits</CardTitle>
              <Clock className="h-4 w-4 text-muted-foreground" />
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold">{cached}</div>
            </CardContent>
          </Card>
        </div>

        {/* Requests Table */}
        <Card>
          <CardHeader>
            <CardTitle>Request Log</CardTitle>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <div className="flex items-center justify-center py-8">
                <div className="text-muted-foreground">Loading requests...</div>
              </div>
            ) : requests.length === 0 ? (
              <div className="flex items-center justify-center py-8">
                <div className="text-muted-foreground">No requests yet</div>
              </div>
            ) : (
              <div className="rounded-lg border">
                <div className="grid grid-cols-12 gap-4 border-b bg-muted/50 px-4 py-3 text-xs font-medium text-muted-foreground">
                  <div className="col-span-2">Time</div>
                  <div className="col-span-2">Request ID</div>
                  <div className="col-span-2 text-center">Tier</div>
                  <div className="col-span-2 text-center">Status</div>
                  <div className="col-span-2 text-center">Latency</div>
                  <div className="col-span-2 text-center">Cost</div>
                </div>
                <div className="divide-y max-h-[500px] overflow-auto">
                  {requests.map((req) => (
                    <div
                      key={req.id}
                      className="grid grid-cols-12 gap-4 px-4 py-3 text-sm hover:bg-muted/30"
                    >
                      <div className="col-span-2 text-muted-foreground">
                        {new Date(req.created_at).toLocaleTimeString()}
                      </div>
                      <div className="col-span-2 font-mono text-xs truncate">
                        {req.request_id}
                      </div>
                      <div className="col-span-2 text-center">
                        <Badge variant="outline" className="capitalize">
                          {req.assigned_tier}
                        </Badge>
                      </div>
                      <div className="col-span-2 text-center">
                        <Badge
                          variant={
                            req.status === "completed"
                              ? "success"
                              : req.status === "failed"
                              ? "destructive"
                              : "secondary"
                          }
                          className="capitalize"
                        >
                          {req.cache_hit ? "cached" : req.status}
                        </Badge>
                      </div>
                      <div className="col-span-2 text-center">
                        {req.total_latency_ms?.toFixed(0) || "-"}ms
                      </div>
                      <div className="col-span-2 text-center font-mono">
                        €{(req.cost_eur || 0).toFixed(4)}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </DashboardLayout>
  );
}
