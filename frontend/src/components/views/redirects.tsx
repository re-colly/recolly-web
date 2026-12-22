"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect } from "react";
import { useChannels, useMe, useWorkspaces } from "@/lib/queries";
import { Spinner } from "@/components/ui/misc";
import { pendingInvitePath } from "@/lib/invite";

const Loading = () => (
  <div className="flex h-full flex-1 items-center justify-center">
    <Spinner />
  </div>
);

/** "/" sends you to an invite you opened, to your first workspace, or to create one, or to log in. */
export function HomeRedirect() {
  const router = useRouter();
  const { data: me, isLoading } = useMe();
  const { data: workspaces } = useWorkspaces();
  useEffect(() => {
    if (isLoading) return;
    if (!me) router.replace("/login");
    else if (workspaces) router.replace(pendingInvitePath() ?? (workspaces[0] ? `/w/${workspaces[0].id}` : "/new"));
  }, [me, isLoading, workspaces, router]);
  return <Loading />;
}

/** "/w/:id" opens the first channel. */
export function WorkspaceRedirect() {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const router = useRouter();
  const { data: channels } = useChannels(workspaceId);
  useEffect(() => {
    const first = channels?.find((c) => !c.archivedAt && c.isMember) ?? channels?.find((c) => !c.archivedAt);
    if (first) router.replace(`/w/${workspaceId}/c/${first.id}`);
  }, [channels, workspaceId, router]);
  return <Loading />;
}

export { Loading };
