using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Data;
using System.Drawing;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Threading;
using System.Runtime.InteropServices;
using System.Diagnostics;

namespace HPNetSDKDemo
{
    public partial class HPNetSDKDemo : Form
    {
        public static HPNetSDKDemo sdkdemo;

        public LocalConfig localconfigWin;
        public Preview previewWin;
        public Playback playbackWin;
        public Download downloadWin;
        public Login LoginWin;
        public VoiceTalkStreamTransport VoicetalkStreamTransportWin;

        public string m_ARCID;
        public string m_ARCKey;
        public string m_PlatFormAddr;
        public bool m_isInit = false;
        public bool m_isExit = false;

        public HPNetSDKDemo()
        {
            InitializeComponent();
            sdkdemo = this;
            localconfigWin = new LocalConfig();
            previewWin = new Preview();
            playbackWin = new Playback();
            downloadWin = new Download();
            VoicetalkStreamTransportWin = new VoiceTalkStreamTransport();
        }

        public void printLogInfo(string strLogInfo)
        {
            if(!m_isExit)
            {
                string strTime = DateTime.Now.ToLocalTime().ToString();
                ListViewItem row = new ListViewItem();
                row.SubItems.Add(strTime);
                row.SubItems.Add(strLogInfo);
                listViewLogInfo.Items.Insert(0, row);
            }
        }

        private void DemoFormClosing(object sender, FormClosingEventArgs e)
        {
            DialogResult dr = MessageBox.Show("Logout?", "Prompt", MessageBoxButtons.YesNo, MessageBoxIcon.Information);

            if (dr == DialogResult.Yes)
            {
                e.Cancel = false;
            }
            else if (dr == DialogResult.No)
            {
                e.Cancel = true;
            }
        }

        private void HPNetSDKDemo_Load(object sender, EventArgs e)
        {
            LoginWin = new Login();
            if(!LoginWin.getLoginInfo(ref m_ARCID, ref m_ARCKey, ref m_PlatFormAddr))
            {
                this.Close();
                return;
            }

            if (!HPNetSDK.HPNet_Init(m_ARCID, m_ARCKey))
            {
                printLogInfo("HPNet_Init failed!");
                return;
            }
            else
            {
                string strTmp = "HPNet_Init succ.";
                printLogInfo(strTmp);
            }
            m_isInit = true;

            HPNet_PLATFORM_ADDR addrStru = new HPNet_PLATFORM_ADDR();
            IntPtr addrInPtr = Marshal.AllocHGlobal(Marshal.SizeOf(addrStru));
            addrStru.szAddr = m_PlatFormAddr;
            Marshal.StructureToPtr(addrStru, addrInPtr, true);
            if (HPNetSDK.HPNet_SetLocalConfig(HPNet_LOCAL_CFG_TYPE.HPNet_LOCAL_CFG_TYPE_PLATFORM_ADDR, addrInPtr))
            {
                string strTmp = "The platfrom config was set succ.";
                printLogInfo(strTmp);
            }
            else
            {
                string strTmp = "HPNet_SetLocalConfig failed[HPNet_LOCAL_CFG_TYPE_PLATFORM_ADDR]! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                printLogInfo(strTmp);
            }

            //version
            byte[] szSDKVersion = new byte[32];
            HPNetSDK.HPNet_GetSDKVersion(szSDKVersion);
            string strSDKVersion = Encoding.UTF8.GetString(szSDKVersion);
            this.Text = "HPNetSDKDemo      Version：" + strSDKVersion;

            previewWin.Show();
            groupBox2.Controls.Clear();
            groupBox2.Controls.Add(previewWin);

            local_config_button.Enabled = true;
            preview_button.Enabled = false;
            playback_button.Enabled = true;
            download_button.Enabled = true;
            button_talk_stream.Enabled = true;
        }


        private void local_config_button_Click(object sender, EventArgs e)
        {
            listViewLogInfo.Hide();
            localconfigWin.Show();
            groupBox2.Controls.Clear();
            groupBox2.Controls.Add(localconfigWin);

            local_config_button.Enabled = false;
            preview_button.Enabled = true;
            playback_button.Enabled = true;
            download_button.Enabled = true;
            button_talk_stream.Enabled = true;

            previewWin.closePriviewSource();
            playbackWin.closePlayBackSource();
        }

        private void voicetalk_stream_button_Click(object sender, EventArgs e)
        {
            listViewLogInfo.Show();
            VoicetalkStreamTransportWin.Show();
            groupBox2.Controls.Clear();
            groupBox2.Controls.Add(VoicetalkStreamTransportWin);

            local_config_button.Enabled = true;
            preview_button.Enabled = true;
            playback_button.Enabled = true;
            download_button.Enabled = true;
            button_talk_stream.Enabled = false;

            previewWin.closePriviewSource();
            playbackWin.closePlayBackSource();
        }

        private void preview_button_Click(object sender, EventArgs e)
        {
            listViewLogInfo.Show();
            previewWin.Show();
            groupBox2.Controls.Clear();
            groupBox2.Controls.Add(previewWin);

            local_config_button.Enabled = true;
            preview_button.Enabled = false;
            playback_button.Enabled = true;
            download_button.Enabled = true;
            button_talk_stream.Enabled = true;

            playbackWin.closePlayBackSource();
        }

        private void playback_button_Click(object sender, EventArgs e)
        {
            listViewLogInfo.Show();
            playbackWin.Show();
            groupBox2.Controls.Clear();
            groupBox2.Controls.Add(playbackWin);

            local_config_button.Enabled = true;
            preview_button.Enabled = true;
            playback_button.Enabled = false;
            download_button.Enabled = true;
            button_talk_stream.Enabled = true;

            previewWin.closePriviewSource();

        }

        private void download_button_Click(object sender, EventArgs e)
        {
            listViewLogInfo.Show();
            downloadWin.Show();
            groupBox2.Controls.Clear();
            groupBox2.Controls.Add(downloadWin);

            local_config_button.Enabled = true;
            preview_button.Enabled = true;
            playback_button.Enabled = true;
            download_button.Enabled = false;
            button_talk_stream.Enabled = true;

            previewWin.closePriviewSource();
            playbackWin.closePlayBackSource();
        }
    }
}
