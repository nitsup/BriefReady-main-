import { createContext, useContext, useState, type ReactNode } from "react";
import type { AnalyzeResponse } from "../types/analysis";

interface AnalysisSessionValue {
  analysis: AnalyzeResponse | null;
  setAnalysis: (analysis: AnalyzeResponse | null) => void;
}

const AnalysisSessionContext = createContext<AnalysisSessionValue | null>(null);

interface AnalysisSessionProviderProps {
  children: ReactNode;
}

export function AnalysisSessionProvider({
  children,
}: AnalysisSessionProviderProps) {
  const [analysis, setAnalysis] = useState<AnalyzeResponse | null>(null);

  return (
    <AnalysisSessionContext.Provider value={{ analysis, setAnalysis }}>
      {children}
    </AnalysisSessionContext.Provider>
  );
}

export function useAnalysisSession(): AnalysisSessionValue {
  const value = useContext(AnalysisSessionContext);
  if (!value) {
    throw new Error("useAnalysisSession must be used within its provider.");
  }
  return value;
}
