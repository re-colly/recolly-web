import { Suspense } from "react";
import { Loading } from "@/components/views/redirects";
import { ChannelView } from "@/components/views/channel-view";

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <ChannelView />
    </Suspense>
  );
}
