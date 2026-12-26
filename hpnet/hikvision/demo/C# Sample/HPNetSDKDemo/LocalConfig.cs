using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Drawing;
using System.Data;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Runtime.InteropServices;

namespace HPNetSDKDemo
{
    public partial class LocalConfig : UserControl
    {

        public LocalConfig()
        {
            InitializeComponent();
        }

        private void LocalConfig_Load(object sender, EventArgs e)
        {
            // PlatForm Config
            HPNet_PLATFORM_ADDR addrStru = new HPNet_PLATFORM_ADDR();
            IntPtr addrInPtr = Marshal.AllocHGlobal(Marshal.SizeOf(addrStru));
            Marshal.StructureToPtr(addrStru, addrInPtr, true);
            if (HPNetSDK.HPNet_GetLocalConfig(out addrInPtr, HPNet_LOCAL_CFG_TYPE.HPNet_LOCAL_CFG_TYPE_PLATFORM_ADDR))
            {
                addrStru = (HPNet_PLATFORM_ADDR)Marshal.PtrToStructure(addrInPtr, typeof(HPNet_PLATFORM_ADDR));
                if (addrStru.szAddr.Length != 0)
                {
                    textPlatFormAddr.Text = addrStru.szAddr;
                }
                HPNetSDK.HPNet_FreeBuf(addrInPtr);
            }
            // ARC Config
            HPNet_AK_AUTH ARCAuthStru = new HPNet_AK_AUTH();
            IntPtr ARCAuthInPtr = Marshal.AllocHGlobal(Marshal.SizeOf(ARCAuthStru));
            Marshal.StructureToPtr(ARCAuthStru, ARCAuthInPtr, true);
            if (HPNetSDK.HPNet_GetLocalConfig(out ARCAuthInPtr, HPNet_LOCAL_CFG_TYPE.HPNet_LOCAL_CFG_TYPE_AK_AUTH))
            {
                ARCAuthStru = (HPNet_AK_AUTH)Marshal.PtrToStructure(ARCAuthInPtr, typeof(HPNet_AK_AUTH));
                textARCID.Text = ARCAuthStru.szAK;
                textARCKey.Text = ARCAuthStru.szSK;
                HPNetSDK.HPNet_FreeBuf(ARCAuthInPtr);
            }
            // HPNetSDKLog Config
            HPNet_LOG_CONFIG LogStru = new HPNet_LOG_CONFIG();
            IntPtr LogInPtr = Marshal.AllocHGlobal(Marshal.SizeOf(LogStru));
            Marshal.StructureToPtr(LogStru, LogInPtr, true);
            LogStru = (HPNet_LOG_CONFIG)Marshal.PtrToStructure(LogInPtr, typeof(HPNet_LOG_CONFIG));
            if (HPNetSDK.HPNet_GetLocalConfig(out LogInPtr, HPNet_LOCAL_CFG_TYPE.HPNet_LOCAL_CFG_TYPE_LOG))
            {
                LogStru = (HPNet_LOG_CONFIG)Marshal.PtrToStructure(LogInPtr, typeof(HPNet_LOG_CONFIG));
                switch (LogStru.iLevel)
                {
                    case 0:
                        cmbLogLevel.SelectedIndex = 0;
                        break;
                    case 1:
                        cmbLogLevel.SelectedIndex = 1;
                        break;
                    case 2:
                        cmbLogLevel.SelectedIndex = 2;
                        break;
                    case 3:
                        cmbLogLevel.SelectedIndex = 3;
                        break;
                    default:
                        break;
                }
                textLogPath.Text = LogStru.szPath;
                HPNetSDK.HPNet_FreeBuf(LogInPtr);
            }
        }

        private void btnPlatFormConfig_Click(object sender, EventArgs e)
        {
            HPNet_PLATFORM_ADDR addrStru = new HPNet_PLATFORM_ADDR();
            IntPtr addrInPtr = Marshal.AllocHGlobal(Marshal.SizeOf(addrStru));
            addrStru.szAddr = textPlatFormAddr.Text;
            Marshal.StructureToPtr(addrStru, addrInPtr, true);
            if (HPNetSDK.HPNet_SetLocalConfig(HPNet_LOCAL_CFG_TYPE.HPNet_LOCAL_CFG_TYPE_PLATFORM_ADDR, addrInPtr))
            {
                string strTmp = "The platfrom config was set succ.";
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            }
            else
            {
                string strTmp = "HPNet_SetLocalConfig failed[HPNet_LOCAL_CFG_TYPE_PLATFORM_ADDR]! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            }
        }

        private void btnARCConfig_Click(object sender, EventArgs e)
        {
            HPNet_AK_AUTH ARCAuthStru = new HPNet_AK_AUTH();
            IntPtr ARCAuthInPtr = Marshal.AllocHGlobal(Marshal.SizeOf(ARCAuthStru));
            ARCAuthStru.szAK = textARCID.Text;
            ARCAuthStru.szSK = textARCKey.Text;
            Marshal.StructureToPtr(ARCAuthStru, ARCAuthInPtr, true);
            if (HPNetSDK.HPNet_SetLocalConfig(HPNet_LOCAL_CFG_TYPE.HPNet_LOCAL_CFG_TYPE_AK_AUTH, ARCAuthInPtr))
            {
                string strTmp = "The ARC config was set Succ.";
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            }
            else
            {
                string strTmp = "HPNet_SetLocalConfig failed[HPNet_LOCAL_CFG_TYPE_AK_AUTH]! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            }
        }

        private void btnBrowse_Click(object sender, EventArgs e)
        {
            FolderBrowserDialog path = new FolderBrowserDialog();
            if(path.ShowDialog() == DialogResult.OK)
            {
                common.FilePath = path.SelectedPath;
                textLogPath.Text = common.FilePath;
            }
            
        }

        public static class common
        {
            private static string path;
            public static string FilePath
            {
                get { return path; }
                set { path = value; }
            }
        }

        private void btnLogConfig_Click(object sender, EventArgs e)
        {
            HPNet_LOG_CONFIG LogStru = new HPNet_LOG_CONFIG();
            IntPtr LogInPtr = Marshal.AllocHGlobal(Marshal.SizeOf(LogStru));
            if ("CLOSE" == cmbLogLevel.Text)
            {
                LogStru.iLevel = 0;
            }
            else if ("DEBUG" == cmbLogLevel.Text)
            {
                LogStru.iLevel = 1;
            }
            else if ("WARN" == cmbLogLevel.Text)
            {
                LogStru.iLevel = 2;
            }
            else
            {
                LogStru.iLevel = 3;
            }
            LogStru.szPath = textLogPath.Text;
            Marshal.StructureToPtr(LogStru, LogInPtr, true);
            if (HPNetSDK.HPNet_SetLocalConfig(HPNet_LOCAL_CFG_TYPE.HPNet_LOCAL_CFG_TYPE_LOG, LogInPtr))
            {
                string strTmp = "The HPNetSDKLog config was set Succ.";
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            }
            else
            {
                string strTmp = "HPNet_SetLocalConfig failed[HPNet_LOCAL_CFG_TYPE_LOG]! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            }
        }
    }
}
