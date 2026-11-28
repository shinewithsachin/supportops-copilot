import { useParams } from "react-router";
import { ChatPanel } from "../components/ChatPanel";

/** The page embed.js loads in an iframe on the business's website. */
export function WidgetPage() {
  const { widgetKey } = useParams();
  if (!widgetKey) return <div className="empty">Missing widget key.</div>;
  return (
    <div className="widget-page">
      <ChatPanel widgetKey={widgetKey} channel="widget" />
    </div>
  );
}
