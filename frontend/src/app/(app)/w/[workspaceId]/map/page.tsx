import { Suspense } from "react";
import { Loading } from "@/components/views/redirects";
import { MemoryMapView } from "@/components/views/memory-map-view";

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <MemoryMapView />
    </Suspense>
  );
}
