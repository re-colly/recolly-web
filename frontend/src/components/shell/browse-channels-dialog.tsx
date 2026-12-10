"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Hash } from "lucide-react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { qk, useChannels } from "@/lib/queries";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/misc";

/** Public channels you haven't joined. Restricted channels never show here. */
export function BrowseChannelsDialog({ workspaceId, open, onClose }: { workspaceId: string; open: boolean; onClose: () => void }) {
  const { data: channels } = useChannels(workspaceId);
  const qc = useQueryClient();
  const router = useRouter();
  const join = useMutation({
    mutationFn: (id: string) => api.joinChannel(id),
    onSuccess: (ch) => {
      void qc.invalidateQueries({ queryKey: qk.channels(workspaceId) });
      onClose();
      router.push(`/w/${workspaceId}/c/${ch.id}`);
    },
  });
  const others = channels?.filter((c) => !c.isMember && !c.archivedAt) ?? [];
  return (
    <Dialog open={open} onClose={onClose} title="Browse channels">
      {others.length === 0 ? (
        <EmptyState title="You're in every public channel" />
      ) : (
        <ul className="divide-y divide-line">
          {others.map((c) => (
            <li key={c.id} className="flex items-center gap-3 py-3">
              <Hash size={15} className="text-muted" />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium">{c.name}</p>
                <p className="text-xs text-muted">{c.memberCount} members</p>
              </div>
              <Button size="sm" variant="secondary" onClick={() => { onClose(); router.push(`/w/${workspaceId}/c/${c.id}`); }}>
                Preview
              </Button>
              <Button size="sm" loading={join.isPending && join.variables === c.id} onClick={() => join.mutate(c.id)}>
                Join
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}
