"use client";

import { DashboardLayout } from "@/components/dashboard-layout";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Settings, Shield, Database, Bell, Key, Globe } from "lucide-react";

export default function SettingsPage() {
  return (
    <DashboardLayout>
      <div className="space-y-6">
        <div>
          <h2 className="text-2xl font-bold tracking-tight">Settings</h2>
          <p className="text-muted-foreground">
            Configure the Cost Control Router
          </p>
        </div>

        <div className="grid gap-6">
          {/* API Configuration */}
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Key className="h-5 w-5 text-muted-foreground" />
                <CardTitle>API Configuration</CardTitle>
              </div>
              <CardDescription>
                Manage API keys and authentication settings
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex items-center justify-between p-4 rounded-lg border">
                <div>
                  <p className="font-medium">API Key Authentication</p>
                  <p className="text-sm text-muted-foreground">Require API key for all requests</p>
                </div>
                <Badge variant="secondary">Disabled</Badge>
              </div>
              <div className="flex items-center justify-between p-4 rounded-lg border">
                <div>
                  <p className="font-medium">Rate Limiting</p>
                  <p className="text-sm text-muted-foreground">100 requests per minute per client</p>
                </div>
                <Badge variant="success">Enabled</Badge>
              </div>
            </CardContent>
          </Card>

          {/* Routing Settings */}
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Settings className="h-5 w-5 text-muted-foreground" />
                <CardTitle>Routing Configuration</CardTitle>
              </div>
              <CardDescription>
                Configure how requests are routed to model tiers
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-4 md:grid-cols-2">
                <div className="p-4 rounded-lg border">
                  <p className="text-sm text-muted-foreground">Confidence Threshold</p>
                  <p className="text-xl font-bold">70%</p>
                  <p className="text-xs text-muted-foreground mt-1">
                    Minimum confidence to route to smaller tier
                  </p>
                </div>
                <div className="p-4 rounded-lg border">
                  <p className="text-sm text-muted-foreground">Optimization Mode</p>
                  <p className="text-xl font-bold">Balanced</p>
                  <p className="text-xs text-muted-foreground mt-1">
                    Balance between cost and quality
                  </p>
                </div>
                <div className="p-4 rounded-lg border">
                  <p className="text-sm text-muted-foreground">Quality Guardrails</p>
                  <Badge variant="success">Enabled</Badge>
                  <p className="text-xs text-muted-foreground mt-1">
                    Prevent downgrading complex queries
                  </p>
                </div>
                <div className="p-4 rounded-lg border">
                  <p className="text-sm text-muted-foreground">Max Retries</p>
                  <p className="text-xl font-bold">3</p>
                  <p className="text-xs text-muted-foreground mt-1">
                    Retry failed requests on other endpoints
                  </p>
                </div>
              </div>
            </CardContent>
          </Card>

          {/* GDPR & Compliance */}
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Shield className="h-5 w-5 text-muted-foreground" />
                <CardTitle>GDPR & Compliance</CardTitle>
              </div>
              <CardDescription>
                Data protection and privacy settings
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-4 md:grid-cols-2">
                <div className="flex items-center justify-between p-4 rounded-lg border">
                  <div>
                    <p className="font-medium">PII Detection</p>
                    <p className="text-sm text-muted-foreground">Auto-detect personal data</p>
                  </div>
                  <Badge variant="success">Enabled</Badge>
                </div>
                <div className="flex items-center justify-between p-4 rounded-lg border">
                  <div>
                    <p className="font-medium">Log Anonymization</p>
                    <p className="text-sm text-muted-foreground">Hash sensitive data in logs</p>
                  </div>
                  <Badge variant="success">Enabled</Badge>
                </div>
                <div className="p-4 rounded-lg border">
                  <p className="text-sm text-muted-foreground">Data Retention</p>
                  <p className="text-xl font-bold">90 days</p>
                </div>
                <div className="p-4 rounded-lg border">
                  <p className="text-sm text-muted-foreground">Deletion Strategy</p>
                  <p className="text-xl font-bold">Hard Delete</p>
                </div>
              </div>
            </CardContent>
          </Card>

          {/* Database */}
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Database className="h-5 w-5 text-muted-foreground" />
                <CardTitle>Database</CardTitle>
              </div>
              <CardDescription>
                Database connection and pool settings
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="grid gap-4 md:grid-cols-3">
                <div className="p-4 rounded-lg border">
                  <p className="text-sm text-muted-foreground">Connection</p>
                  <Badge variant="success" className="mt-1">Connected</Badge>
                </div>
                <div className="p-4 rounded-lg border">
                  <p className="text-sm text-muted-foreground">Pool Size</p>
                  <p className="text-xl font-bold">20</p>
                </div>
                <div className="p-4 rounded-lg border">
                  <p className="text-sm text-muted-foreground">Max Overflow</p>
                  <p className="text-xl font-bold">10</p>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>
    </DashboardLayout>
  );
}
