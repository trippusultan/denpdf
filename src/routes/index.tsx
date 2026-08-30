import { createFileRoute } from "@tanstack/react-router";
import { Studio } from "@/features/denpdf/studio";

export const Route = createFileRoute("/")({ component: Home });

function Home() {
  return <Studio />;
}
