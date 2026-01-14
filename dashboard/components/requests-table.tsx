"use client";

import { useState } from "react";
import { format } from "date-fns";
import { ChevronDown, ChevronUp, ExternalLink, Search } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface Request {
  id: string;
  timestamp: string;
  prompt: string;
  tier: "small" | "medium" | "large";
  latency: number;
  cost: number;
  cached: boolean;
  complexity: string;
}

interface RequestsTableProps {
  requests?: Request[];
}

const defaultRequests: Request[] = [
  {
    id: "req_1",
    timestamp: "2026-01-14T15:00:00.000Z",
    prompt: "What is the capital of France?",
    tier: "small",
    latency: 85,
    cost: 0.0012,
    cached: false,
    complexity: "simple",
  },
  {
    id: "req_2",
    timestamp: "2026-01-14T14:59:00.000Z",
    prompt: "Explain quantum computing in simple terms...",
    tier: "medium",
    latency: 245,
    cost: 0.0089,
    cached: false,
    complexity: "moderate",
  },
  {
    id: "req_3",
    timestamp: "2026-01-14T14:58:00.000Z",
    prompt: "Write a Python function to merge two sorted arrays",
    tier: "medium",
    latency: 12,
    cost: 0.0,
    cached: true,
    complexity: "moderate",
  },
  {
    id: "req_4",
    timestamp: "2026-01-14T14:57:00.000Z",
    prompt: "Analyze the implications of climate change on global economics...",
    tier: "large",
    latency: 520,
    cost: 0.0245,
    cached: false,
    complexity: "complex",
  },
  {
    id: "req_5",
    timestamp: "2026-01-14T14:56:00.000Z",
    prompt: "Hello, how are you?",
    tier: "small",
    latency: 45,
    cost: 0.0008,
    cached: false,
    complexity: "simple",
  },
];

const tierColors = {
  small: "success",
  medium: "warning",
  large: "default",
} as const;

export function RequestsTable({ requests = defaultRequests }: RequestsTableProps) {
  const [expandedRow, setExpandedRow] = useState<string | null>(null);
  const [filter, setFilter] = useState<string>("");

  const filteredRequests = requests.filter(
    (req) =>
      req.prompt.toLowerCase().includes(filter.toLowerCase()) ||
      req.tier.includes(filter.toLowerCase())
  );

  return (
    <Card>
      <CardHeader className="pb-4">
        <div className="flex items-center justify-between">
          <CardTitle className="text-base font-medium">Recent Requests</CardTitle>
          <div className="relative">
            <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
            <input
              type="text"
              placeholder="Filter requests..."
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              className="h-9 w-64 rounded-md border bg-transparent pl-8 pr-3 text-sm outline-none ring-offset-background placeholder:text-muted-foreground focus:ring-2 focus:ring-ring"
            />
          </div>
        </div>
      </CardHeader>
      <CardContent>
        <div className="rounded-lg border">
          {/* Table Header */}
          <div className="grid grid-cols-12 gap-4 border-b bg-muted/50 px-4 py-3 text-xs font-medium text-muted-foreground">
            <div className="col-span-1">Time</div>
            <div className="col-span-4">Prompt</div>
            <div className="col-span-2 text-center">Tier</div>
            <div className="col-span-2 text-center">Latency</div>
            <div className="col-span-2 text-center">Cost</div>
            <div className="col-span-1"></div>
          </div>

          {/* Table Body */}
          <div className="divide-y">
            {filteredRequests.map((request) => (
              <div key={request.id}>
                <div
                  className={cn(
                    "grid grid-cols-12 gap-4 px-4 py-3 text-sm transition-colors hover:bg-muted/30",
                    expandedRow === request.id && "bg-muted/30"
                  )}
                >
                  <div className="col-span-1 text-muted-foreground">
                    {format(new Date(request.timestamp), "HH:mm:ss")}
                  </div>
                  <div className="col-span-4 truncate font-medium">
                    {request.prompt}
                  </div>
                  <div className="col-span-2 text-center">
                    <Badge variant={tierColors[request.tier]} className="capitalize">
                      {request.tier}
                    </Badge>
                  </div>
                  <div className="col-span-2 text-center">
                    <span
                      className={cn(
                        request.cached && "text-success",
                        !request.cached && request.latency > 300 && "text-warning"
                      )}
                    >
                      {request.latency}ms
                      {request.cached && (
                        <span className="ml-1 text-xs">(cached)</span>
                      )}
                    </span>
                  </div>
                  <div className="col-span-2 text-center font-mono">
                    €{request.cost.toFixed(4)}
                  </div>
                  <div className="col-span-1 text-right">
                    <Button
                      variant="ghost"
                      size="sm"
                      className="h-7 w-7 p-0"
                      onClick={() =>
                        setExpandedRow(expandedRow === request.id ? null : request.id)
                      }
                    >
                      {expandedRow === request.id ? (
                        <ChevronUp className="h-4 w-4" />
                      ) : (
                        <ChevronDown className="h-4 w-4" />
                      )}
                    </Button>
                  </div>
                </div>

                {/* Expanded Details */}
                {expandedRow === request.id && (
                  <div className="border-t bg-muted/20 px-4 py-3">
                    <div className="grid grid-cols-3 gap-4 text-sm">
                      <div>
                        <span className="text-xs text-muted-foreground">
                          Full Prompt
                        </span>
                        <p className="mt-1">{request.prompt}</p>
                      </div>
                      <div>
                        <span className="text-xs text-muted-foreground">
                          Complexity
                        </span>
                        <p className="mt-1 capitalize">{request.complexity}</p>
                      </div>
                      <div>
                        <span className="text-xs text-muted-foreground">
                          Request ID
                        </span>
                        <p className="mt-1 font-mono text-xs">{request.id}</p>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
