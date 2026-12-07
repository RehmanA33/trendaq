import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Account, type Settings, type SymbolInfo } from "./api";
import { useStore } from "./store";

export const useAccounts = () =>
  useQuery({
    queryKey: ["accounts"],
    queryFn: () => api<{ accounts: Account[] }>("/accounts"),
    refetchInterval: 15000,
  });

export const useSettings = () => useQuery({ queryKey: ["settings"], queryFn: () => api<Settings>("/settings"), staleTime: 60000 });

export const useSaveSettings = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: Partial<Settings>) => api<Settings>("/settings", { method: "PUT", json: v }),
    onSuccess: (s) => {
      qc.setQueryData(["settings"], s);
      qc.invalidateQueries({ queryKey: ["watchlist"] });
    },
  });
};

export const useWatchlist = () => {
  const aid = useStore((s) => s.accountId);
  return useQuery({
    queryKey: ["watchlist", aid],
    queryFn: () => api<{ symbols: string[] }>(`/${aid}/watchlist`),
    enabled: !!aid,
    staleTime: 5 * 60000,
  });
};

export const useSymbolInfo = (symbol: string | null | undefined) => {
  const aid = useStore((s) => s.accountId);
  return useQuery({
    queryKey: ["symbol", aid, symbol],
    queryFn: () => api<SymbolInfo>(`/${aid}/symbol/${encodeURIComponent(symbol!)}`),
    enabled: !!aid && !!symbol,
    staleTime: 5 * 60000,
  });
};
