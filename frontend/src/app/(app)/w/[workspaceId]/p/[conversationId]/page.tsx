import { Suspense } from "react";
import { Loading } from "@/components/views/redirects";
import { PrivateChatView } from "@/components/views/private-chat-view";

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <PrivateChatView />
    </Suspense>
  );
}
