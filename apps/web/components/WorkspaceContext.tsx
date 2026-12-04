"use client";

import { createContext, useContext } from "react";
import type { FieldDef, Workspace } from "@/lib/api";

export type WorkspaceCtx = { workspace: Workspace; fields: FieldDef[]; refresh: () => void };
export const WorkspaceContext = createContext<WorkspaceCtx | null>(null);
export const useWorkspace = () => useContext(WorkspaceContext)!;
