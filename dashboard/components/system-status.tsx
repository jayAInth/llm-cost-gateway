"use client";

import { Database, Server, Zap, CheckCircle2, XCircle, AlertCircle } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { cn } from "@/lib/utils";

interface ComponentStatus {
  status: "healthy" | "degraded" | "unhealthy";
  details?: string;
}

interface SystemStatusProps {
  database?: ComponentStatus & { connectionPool?: number };
  cache?: ComponentStatus & { hitRate?: number; entries?: number };
  models?: Record<string, ComponentStatus & { healthyEndpoints?: number; totalEndpoints?: number }>;
}

const StatusIcon = ({ status }: { status: string }) => {
  if (status === "healthy") {
    return <CheckCircle2 className="h-4 w-4 text-success" />;
  }
  if (status === "degraded") {
    return <AlertCircle className="h-4 w-4 text-warning" />;
  }
  return <XCircle className="h-4 w-4 text-destructive" />;
};

export function SystemStatus({ database, cache, models }: SystemStatusProps) {
  return (
    <Card>
      <CardHeader className="pb-4">
        <CardTitle className="text-base font-medium">System Status</CardTitle>
      </CardHeader>
      <CardContent className="space-y-6">
        {/* Database Status */}
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Database className="h-4 w-4 text-muted-foreground" />
              <span className="text-sm font-medium">Database</span>
            </div>
            <StatusIcon status={database?.status || "healthy"} />
          </div>
          {database?.connectionPool !== undefined && (
            <div className="space-y-1">
              <div className="flex justify-between text-xs text-muted-foreground">
                <span>Connection Pool</span>
                <span>{database.connectionPool}%</span>
              </div>
              <Progress value={database.connectionPool} className="h-1.5" />
            </div>
          )}
        </div>

        {/* Cache Status */}
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Zap className="h-4 w-4 text-muted-foreground" />
              <span className="text-sm font-medium">Cache</span>
            </div>
            <StatusIcon status={cache?.status || "healthy"} />
          </div>
          <div className="grid grid-cols-2 gap-4 text-xs">
            <div>
              <span className="text-muted-foreground">Hit Rate</span>
              <p className="font-medium">{((cache?.hitRate || 0) * 100).toFixed(1)}%</p>
            </div>
            <div>
              <span className="text-muted-foreground">Entries</span>
              <p className="font-medium">{(cache?.entries || 0).toLocaleString()}</p>
            </div>
          </div>
        </div>

        {/* Model Tiers */}
        <div className="space-y-3">
          <div className="flex items-center gap-2">
            <Server className="h-4 w-4 text-muted-foreground" />
            <span className="text-sm font-medium">Model Tiers</span>
          </div>
          <div className="space-y-2">
            {Object.entries(models || { small: { status: "healthy", healthyEndpoints: 3, totalEndpoints: 3 }, medium: { status: "healthy", healthyEndpoints: 2, totalEndpoints: 2 }, large: { status: "healthy", healthyEndpoints: 1, totalEndpoints: 1 } }).map(
              ([tier, info]) => (
                <div
                  key={tier}
                  className="flex items-center justify-between rounded-lg bg-muted/50 px-3 py-2"
                >
                  <div className="flex items-center gap-2">
                    <StatusIcon status={info.status} />
                    <span className="text-sm capitalize">{tier}</span>
                  </div>
                  <span className="text-xs text-muted-foreground">
                    {info.healthyEndpoints || 0}/{info.totalEndpoints || 0} endpoints
                  </span>
                </div>
              )
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
