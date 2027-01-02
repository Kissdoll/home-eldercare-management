package org.changqing.eldercare;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.List;
import java.util.Objects;

public final class MainActivity extends Activity {
    private static final String DEMO_URL = "https://kissdoll.github.io/home-eldercare-management/";
    private static final int CHOOSE_FILE = 501;
    private static final int ASK_MEDIA = 502;
    private static final int GREEN = Color.rgb(22, 62, 58);
    private static final int PALE = Color.rgb(243, 248, 246);

    private WebView desk;
    private ProgressBar progress;
    private LinearLayout errorPanel;
    private TextView siteStatus;
    private String serviceUrl;
    private ValueCallback<Uri[]> fileSelection;
    private PermissionRequest mediaRequest;
    private boolean mainFrameFailed;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        serviceUrl = getPreferences(MODE_PRIVATE).getString("serviceUrl", DEMO_URL);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(PALE);
        setContentView(root);

        LinearLayout bar = new LinearLayout(this);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(dp(14), dp(8), dp(12), dp(8));
        bar.setBackgroundColor(GREEN);
        root.addView(bar, new LinearLayout.LayoutParams(-1, -2));
        ImageView icon = new ImageView(this);
        icon.setImageResource(org.changqing.eldercare.R.drawable.ic_home);
        bar.addView(icon, new LinearLayout.LayoutParams(dp(36), dp(36)));

        LinearLayout names = new LinearLayout(this);
        names.setOrientation(LinearLayout.VERTICAL);
        names.setPadding(dp(9), 0, dp(5), 0);
        TextView title = text("长青居家养老", 17, Color.WHITE);
        title.setTypeface(null, Typeface.BOLD);
        names.addView(title);
        siteStatus = text("", 11, Color.rgb(192, 224, 215));
        names.addView(siteStatus);
        bar.addView(names, new LinearLayout.LayoutParams(0, -2, 1));
        Button connection = button("服务连接");
        connection.setOnClickListener(v -> chooseService());
        bar.addView(connection);

        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setMax(100);
        root.addView(progress, new LinearLayout.LayoutParams(-1, dp(3)));

        FrameLayout content = new FrameLayout(this);
        root.addView(content, new LinearLayout.LayoutParams(-1, 0, 1));
        desk = new WebView(this);
        desk.setBackgroundColor(PALE);
        content.addView(desk, new FrameLayout.LayoutParams(-1, -1));
        if ((getApplicationInfo().flags & android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            WebView.setWebContentsDebuggingEnabled(true);
        }
        configureWebView();

        errorPanel = new LinearLayout(this);
        errorPanel.setOrientation(LinearLayout.VERTICAL);
        errorPanel.setGravity(Gravity.CENTER);
        errorPanel.setPadding(dp(24), dp(24), dp(24), dp(24));
        errorPanel.setBackgroundColor(PALE);
        errorPanel.addView(text("暂时连不上服务台", 22, GREEN));
        TextView hint = text("请检查网络连接，或切换到可访问的服务地址。", 15, GREEN);
        hint.setPadding(0, dp(12), 0, dp(16));
        errorPanel.addView(hint);
        Button retry = button("重新连接");
        retry.setOnClickListener(v -> openDesk());
        errorPanel.addView(retry);
        Button change = button("切换服务地址");
        change.setOnClickListener(v -> chooseService());
        errorPanel.addView(change);
        content.addView(errorPanel, new FrameLayout.LayoutParams(-1, -1));
        openDesk();
    }

    private void configureWebView() {
        WebSettings settings = desk.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(true);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        CookieManager.getInstance().setAcceptThirdPartyCookies(desk, false);
        desk.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                if (!request.isForMainFrame()) return false;
                Uri uri = request.getUrl();
                if (sameOriginAndPath(uri)) return false;
                String scheme = uri.getScheme();
                if (request.hasGesture() && ("https".equals(scheme) || "tel".equals(scheme) || "mailto".equals(scheme))) {
                    try { startActivity(new Intent(Intent.ACTION_VIEW, uri)); }
                    catch (ActivityNotFoundException ignored) { }
                }
                return true;
            }

            @Override public void onPageFinished(WebView view, String url) {
                if (sameOriginAndPath(Uri.parse(url))) view.getSettings().setCacheMode(WebSettings.LOAD_DEFAULT);
            }

            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) showConnectionFailure();
            }

            @Override public void onReceivedHttpError(WebView view, WebResourceRequest request, android.webkit.WebResourceResponse response) {
                if (request.isForMainFrame()) showConnectionFailure();
            }
        });
        desk.setWebChromeClient(new WebChromeClient() {
            @Override public void onProgressChanged(WebView view, int value) {
                progress.setProgress(value);
                progress.setVisibility(value >= 100 || mainFrameFailed ? View.GONE : View.VISIBLE);
            }

            @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams options) {
                if (!sameOriginAndPath(Uri.parse(view.getUrl() == null ? "" : view.getUrl()))) return false;
                if (fileSelection != null) fileSelection.onReceiveValue(null);
                fileSelection = callback;
                try {
                    startActivityForResult(options.createIntent(), CHOOSE_FILE);
                    return true;
                } catch (ActivityNotFoundException e) {
                    fileSelection = null;
                    callback.onReceiveValue(null);
                    return false;
                }
            }

            @Override public void onPermissionRequest(PermissionRequest request) {
                if (!sameOrigin(request.getOrigin(), Uri.parse(serviceUrl)) || mediaRequest != null) {
                    request.deny();
                    return;
                }
                List<String> needed = new ArrayList<>();
                for (String resource : request.getResources()) {
                    String permission = androidPermission(resource);
                    if (permission == null) { request.deny(); return; }
                    if (checkSelfPermission(permission) != PackageManager.PERMISSION_GRANTED) needed.add(permission);
                }
                if (needed.isEmpty()) request.grant(request.getResources());
                else {
                    mediaRequest = request;
                    requestPermissions(needed.toArray(new String[0]), ASK_MEDIA);
                }
            }

            @Override public void onPermissionRequestCanceled(PermissionRequest request) {
                if (mediaRequest == request) mediaRequest = null;
            }
        });
    }

    private static String androidPermission(String resource) {
        if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(resource)) return Manifest.permission.CAMERA;
        if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(resource)) return Manifest.permission.RECORD_AUDIO;
        return null;
    }

    private void openDesk() {
        mainFrameFailed = false;
        errorPanel.setVisibility(View.GONE);
        desk.setVisibility(View.VISIBLE);
        siteStatus.setText(DEMO_URL.equals(serviceUrl) ? "在线课程演示" : "社区服务连接");
        desk.getSettings().setCacheMode(WebSettings.LOAD_NO_CACHE);
        Uri.Builder url = Uri.parse(serviceUrl).buildUpon().appendQueryParameter("app", "android");
        if (DEMO_URL.equals(serviceUrl)) {
            url.appendQueryParameter("app_version", "1.0.1");
        }
        desk.loadUrl(url.build().toString());
    }

    private void showConnectionFailure() {
        mainFrameFailed = true;
        errorPanel.setVisibility(View.VISIBLE);
        progress.setVisibility(View.GONE);
    }

    private void chooseService() {
        EditText address = new EditText(this);
        address.setSingleLine();
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        address.setText(serviceUrl);
        LinearLayout field = new LinearLayout(this);
        field.setPadding(dp(22), 0, dp(22), 0);
        field.addView(address, new LinearLayout.LayoutParams(-1, -2));
        AlertDialog dialog = new AlertDialog.Builder(this)
            .setTitle("连接居家养老服务台")
            .setMessage("填写社区提供的 HTTPS 地址可使用该服务台的数据。在线演示使用独立示例数据。")
            .setView(field)
            .setNegativeButton("取消", null)
            .setNeutralButton("在线演示", (d, w) -> saveService(DEMO_URL))
            .setPositiveButton("连接", null).create();
        dialog.setOnShowListener(v -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(button -> {
            String value = address.getText().toString().trim();
            Uri uri = Uri.parse(value);
            boolean allowed = "https".equals(uri.getScheme()) || ("http".equals(uri.getScheme()) && "10.0.2.2".equals(uri.getHost()));
            if (!allowed || uri.getHost() == null || uri.getUserInfo() != null || uri.getQuery() != null || uri.getFragment() != null) {
                address.setError("请输入完整的 HTTPS 服务地址");
                return;
            }
            dialog.dismiss();
            saveService(value.endsWith("/") ? value : value + "/");
        }));
        dialog.show();
    }

    private void saveService(String value) {
        if (!Objects.equals(serviceUrl, value)) desk.clearHistory();
        serviceUrl = value;
        getPreferences(MODE_PRIVATE).edit().putString("serviceUrl", value).apply();
        openDesk();
    }

    private boolean sameOriginAndPath(Uri uri) {
        Uri base = Uri.parse(serviceUrl);
        return sameOrigin(uri, base) && uri.getPath() != null && uri.getPath().startsWith(base.getPath());
    }

    private static boolean sameOrigin(Uri a, Uri b) {
        return Objects.equals(a.getScheme(), b.getScheme()) && Objects.equals(a.getHost(), b.getHost())
            && effectivePort(a) == effectivePort(b);
    }

    private static int effectivePort(Uri uri) {
        return uri.getPort() < 0 ? ("https".equals(uri.getScheme()) ? 443 : 80) : uri.getPort();
    }

    @Override protected void onActivityResult(int code, int result, Intent content) {
        super.onActivityResult(code, result, content);
        if (code == CHOOSE_FILE && fileSelection != null) {
            fileSelection.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, content));
            fileSelection = null;
        }
    }

    @Override public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code != ASK_MEDIA || mediaRequest == null) return;
        PermissionRequest request = mediaRequest;
        mediaRequest = null;
        if (!sameOrigin(request.getOrigin(), Uri.parse(serviceUrl))) { request.deny(); return; }
        for (String resource : request.getResources()) {
            if (checkSelfPermission(androidPermission(resource)) != PackageManager.PERMISSION_GRANTED) {
                request.deny();
                return;
            }
        }
        request.grant(request.getResources());
    }

    @Override public void onBackPressed() {
        if (mainFrameFailed) { finish(); return; }
        desk.evaluateJavascript("(()=>{const dialogs=document.querySelectorAll('dialog[open]');"
            + "if(dialogs.length){const d=dialogs[dialogs.length-1];if(d.requestClose)d.requestClose();else d.close();return true;}"
            + "const toggle=document.querySelector('.nav-drawer-open .sidebar-close');"
            + "if(toggle){toggle.click();return true;}return false;})()", handled -> {
                if (!"true".equals(handled)) {
                    if (desk.canGoBack()) desk.goBack();
                    else finish();
                }
            });
    }

    @Override protected void onDestroy() {
        if (fileSelection != null) fileSelection.onReceiveValue(null);
        if (mediaRequest != null) mediaRequest.deny();
        if (desk != null) {
            ((ViewGroup) desk.getParent()).removeView(desk);
            desk.destroy();
        }
        super.onDestroy();
    }

    private TextView text(String label, int sp, int color) {
        TextView view = new TextView(this);
        view.setText(label);
        view.setTextSize(sp);
        view.setTextColor(color);
        return view;
    }

    private Button button(String label) {
        Button view = new Button(this);
        view.setText(label);
        view.setAllCaps(false);
        view.setTextColor(GREEN);
        view.setPadding(dp(12), dp(5), dp(12), dp(5));
        view.setMinHeight(dp(44));
        GradientDrawable background = new GradientDrawable();
        background.setColor(Color.rgb(222, 241, 232));
        background.setCornerRadius(dp(12));
        view.setBackground(background);
        return view;
    }

    private int dp(int size) { return Math.round(getResources().getDisplayMetrics().density * size); }
}
