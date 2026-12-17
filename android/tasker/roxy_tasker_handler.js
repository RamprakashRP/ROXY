// ROXY S26 Ultra Tasker Bridge JavaScriptlet
// 1. Set Tasker global %ROXY_S26_TOKEN to your Samsung S26 Ultra Bearer token.
// 2. Use Tasker Action: Net -> HTTP Request
//      Method: GET
//      URL: https://roxy.ramprakashraja.dev/v1/bridges/s26-ultra/poll
//      Headers: Authorization:Bearer %ROXY_S26_TOKEN
// 3. Follow with Code -> JavaScriptlet containing this script (populates %roxy_dial_number, %roxy_dial_name, %roxy_alert_title, %roxy_alert_body).

(function () {
  var raw = typeof http_data !== "undefined" ? http_data : "";
  setLocal("roxy_dial_number", "");
  setLocal("roxy_dial_name", "");
  setLocal("roxy_alert_title", "");
  setLocal("roxy_alert_body", "");

  if (!raw) return;
  try {
    var data = JSON.parse(raw);
    if (data.has_call) {
      if (data.first_call_number) {
        setLocal("roxy_dial_number", String(data.first_call_number));
      }
      if (data.first_call_contact) {
        setLocal("roxy_dial_name", String(data.first_call_contact));
      }
    }
    if (data.has_notifications) {
      setLocal("roxy_alert_title", String(data.first_notification_title || "ROXY Alert"));
      setLocal("roxy_alert_body", String(data.first_notification_message || ""));
    }
  } catch (e) {
    // Ignore transient empty/non-JSON responses
  }
})();
