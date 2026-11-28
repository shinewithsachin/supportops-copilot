/*
 * SupportOps Copilot chat widget loader.
 * <script src="https://YOUR-APP/embed.js" data-widget-key="wk_..." async></script>
 * Adds a floating chat button that opens the widget in an iframe.
 */
(function () {
  var script = document.currentScript;
  if (!script) return;
  var key = script.getAttribute("data-widget-key");
  if (!key) {
    console.warn("SupportOps: missing data-widget-key");
    return;
  }
  var origin = new URL(script.src).origin;
  var color = script.getAttribute("data-color") || "#2f6f5e";
  var open = false;

  var frame = document.createElement("iframe");
  frame.src = origin + "/widget/" + encodeURIComponent(key);
  frame.title = "Customer support chat";
  frame.style.cssText =
    "position:fixed;bottom:88px;right:20px;width:380px;max-width:calc(100vw - 32px);" +
    "height:600px;max-height:calc(100vh - 120px);border:0;border-radius:16px;" +
    "box-shadow:0 12px 40px rgba(0,0,0,.25);z-index:2147483646;display:none;background:#fff;";

  var button = document.createElement("button");
  button.type = "button";
  button.setAttribute("aria-label", "Open support chat");
  button.style.cssText =
    "position:fixed;bottom:20px;right:20px;width:56px;height:56px;border-radius:50%;border:0;" +
    "background:" + color + ";color:#fff;cursor:pointer;z-index:2147483647;" +
    "box-shadow:0 6px 20px rgba(0,0,0,.25);font-size:24px;line-height:56px;";
  button.textContent = "\u{1F4AC}";
  button.onclick = function () {
    open = !open;
    frame.style.display = open ? "block" : "none";
    button.textContent = open ? "×" : "\u{1F4AC}";
    button.setAttribute("aria-label", open ? "Close support chat" : "Open support chat");
  };

  document.body.appendChild(frame);
  document.body.appendChild(button);
})();
