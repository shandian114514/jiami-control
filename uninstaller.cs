using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;
using System.Reflection;
using Microsoft.Win32;

[assembly: AssemblyTitle("嘉米智控 卸载程序")]
[assembly: AssemblyProduct("嘉米智控")]
[assembly: AssemblyCompany("Lightning")]
[assembly: AssemblyDescription("嘉米智控 · 米家设备桌面控制端")]
[assembly: AssemblyFileVersion("1.0.0.0")]
[assembly: AssemblyVersion("1.0.0.0")]

class Program
{
    [STAThread]
    static void Main(string[] args)
    {
        string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        bool silent = Array.Exists(args, a => a.Equals("/quiet", StringComparison.OrdinalIgnoreCase)
                                            || a.Equals("/s", StringComparison.OrdinalIgnoreCase));
        DialogResult r = DialogResult.Yes;
        if (!silent)
        {
            r = MessageBox.Show(
                "确定要卸载「嘉米智控」吗？\n\n将删除程序文件、桌面/开始菜单快捷方式、卸载登记项。\n同时清除 Windows 凭据管理器里的米家登录 token，\n重装后需要重新登录；设备配置和本地记录会保留。",
                "嘉米智控 · 卸载", MessageBoxButtons.YesNo, MessageBoxIcon.Question,
                MessageBoxDefaultButton.Button2);
        }
        if (r != DialogResult.Yes) return;

        foreach (string name in new string[] { "嘉米智控", "JiaMiControl" })
        {
            try
            {
                foreach (Process p in Process.GetProcessesByName(name))
                {
                    try { p.Kill(); p.WaitForExit(3000); } catch { }
                }
            }
            catch { }
        }

        // 清除 Windows 凭据管理器里的米家登录 token，避免重装后自动登录旧账号
        foreach (string target in new string[] { "JiaMiControl", "mijia_auth@JiaMiControl" })
        {
            try
            {
                ProcessStartInfo ck = new ProcessStartInfo("cmdkey.exe", "/delete:" + target);
                ck.UseShellExecute = false;
                ck.CreateNoWindow = true;
                ck.WindowStyle = ProcessWindowStyle.Hidden;
                Process p = Process.Start(ck);
                if (p != null) p.WaitForExit(3000);
            }
            catch { }
        }

        string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
        string appdata = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
        string[] links = new string[] {
            Path.Combine(desktop, "嘉米智控.lnk"),
            Path.Combine(appdata, @"Microsoft\Windows\Start Menu\Programs\嘉米智控.lnk"),
            Path.Combine(appdata, @"Microsoft\Windows\Start Menu\Programs\Startup\嘉米智控.lnk")
        };
        foreach (string p in links)
        {
            try { if (File.Exists(p)) File.Delete(p); } catch { }
        }

        try
        {
            Registry.CurrentUser.DeleteSubKeyTree(
                @"Software\Microsoft\Windows\CurrentVersion\Uninstall\JiaMiControl", false);
        }
        catch { }

        try
        {
            // PowerShell 负责删除正在运行的本目录；延迟 2 秒等本进程退出。
            string esc = dir.Replace("'", "''");
            string psArgs = "-NoProfile -WindowStyle Hidden -Command \"Start-Sleep -Seconds 2; " +
                          "Remove-Item -LiteralPath '" + esc + "' -Recurse -Force -ErrorAction SilentlyContinue\"";
            ProcessStartInfo psi = new ProcessStartInfo("powershell.exe", psArgs);
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.WindowStyle = ProcessWindowStyle.Hidden;
            Process.Start(psi);
        }
        catch { }

        if (!silent)
            MessageBox.Show("嘉米智控已卸载。\n\n程序目录将在几秒后删除。",
                            "嘉米智控", MessageBoxButtons.OK, MessageBoxIcon.Information);
    }
}

