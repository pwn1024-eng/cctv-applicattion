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
using HPNetSDKDemo.pubilc;
using System.IO;

namespace HPNetSDKDemo
{
    public partial class Download : UserControl
    {
        public static Download download;
        public ChannelInput m_channelList = new ChannelInput();
        public SearchVideo m_searchVideo = new SearchVideo();

        private static DownloadCallBack fnDOWNLOAD_CB_Func = new DownloadCallBack(downloadDataCB);
        private int m_iChannelNo = -1;
        private string m_StartTime;
        private string m_StopTime;
        private string m_DeviceSerial;
        private int m_iDownloadHandle = -1;
        private string m_SvaePath;

        Stream m_file = null;
        BinaryWriter m_bw = null;

        public Download()
        {
            InitializeComponent();

            download = this;

            m_searchVideo.setDownloadEnable(true);
        }

        private void Download_Load(object sender, EventArgs e)
        {
            m_searchVideo.Show();
            groupBox_searchVideo.Controls.Clear();
            groupBox_searchVideo.Controls.Add(m_searchVideo);

            m_searchVideo.downloadTime.Show();
            groupBox_downloadTime.Controls.Clear();
            groupBox_downloadTime.Controls.Add(m_searchVideo.downloadTime);

            btnDownLoadStart.Enabled = true;
            btnDownLoadStop.Enabled = false;
        }

        private void btnBrowse_Click(object sender, EventArgs e)
        {
            FolderBrowserDialog path = new FolderBrowserDialog();
            path.ShowDialog();
            common.FilePath = path.SelectedPath;
            textSavePath.Text = common.FilePath;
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

        private void btnDownLoadStart_Click(object sender, EventArgs e)
        {
            m_DeviceSerial = m_searchVideo.getDeviceSerial();
            if (string.IsNullOrEmpty(m_DeviceSerial))
            {
                string strTep = "The device serial is empty! Please select a device.";
                HPNetSDKDemo.sdkdemo.printLogInfo(strTep);
                return;
            }

            m_searchVideo.getDeviceChannelNo(ref m_iChannelNo);
            m_searchVideo.downloadTime.getDownloadTime(ref m_StartTime, ref m_StopTime);

            HPNet_DOWNLOAD_PARAM struDownloadParam = new HPNet_DOWNLOAD_PARAM();
            struDownloadParam.iChannelNo = m_iChannelNo;
            struDownloadParam.pDataCallBack = fnDOWNLOAD_CB_Func;
            struDownloadParam.szStartTime = m_StartTime;
            struDownloadParam.szStopTime = m_StopTime;
            struDownloadParam.szSafeKey = textVideoKey.Text;

            m_SvaePath = textSavePath.Text;
            string strFileName = DateTime.Now.Year.ToString() + DateTime.Now.Month.ToString() + DateTime.Now.Day.ToString() + DateTime.Now.Hour.ToString()
                + DateTime.Now.Minute.ToString() + DateTime.Now.Second.ToString() + ".mp4";
            struDownloadParam.szSaveFile = m_SvaePath + "\\HPNetSDKRecord\\" + strFileName;

            m_iDownloadHandle = HPNetSDK.HPNet_StartDownloadFile(m_DeviceSerial, ref struDownloadParam, this.Handle);
            if(-1 == m_iDownloadHandle)
            {
                string strTmp = "HPNet_StartDownloadFile failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return;
            }

            HPNetSDKDemo.sdkdemo.printLogInfo("Download started succ.");

            btnDownLoadStart.Enabled = false;
            btnDownLoadStop.Enabled = true;
        }

        public static void downloadDataCB(int iDownloadHandle, int iType, int iSubType, IntPtr pData, int iLen, IntPtr pUser)
        {
            if(0 == iType && iLen <= 0)
            {
                return;
            }

            if(0 == iType && null == download.m_file && null == download.m_bw)
            {
                string strFileName = DateTime.Now.Year.ToString() + DateTime.Now.Month.ToString() + DateTime.Now.Day.ToString() + DateTime.Now.Hour.ToString()
                + DateTime.Now.Minute.ToString() + DateTime.Now.Second.ToString() + ".mp4";
                download.m_file = new FileStream(download.m_SvaePath + "\\" + strFileName, FileMode.Create);
                download.m_bw = new BinaryWriter(download.m_file);
            }

            if(0 == iType && (int)DataType.NET_DVR_SYSHEAD == iSubType)
            {
                byte[] strStreamHead = new byte[iLen];
                Marshal.Copy(pData, strStreamHead, 0, iLen);
                download.m_bw.Write(strStreamHead, 0, iLen);
            }
            else if(0 == iType && (int)DataType.NET_DVR_STREAMDATA == iSubType)
            {
                byte[] strStreamData = new byte[iLen];
                Marshal.Copy(pData, strStreamData, 0, iLen);
                download.m_bw.Write(strStreamData, 0, iLen);
            }
            else if(1 == iType && (int)MessageType.INS_DOWNLOAD_EXCEPTION == iSubType)
            {
                return;
            }
            else if(1 == iType && (int)MessageType.INS_DOWNLOAD_STOP == iSubType)
            {
                return;
            }
        }

        private void btnDownLoadStop_Click(object sender, EventArgs e)
        {
            if(m_iDownloadHandle != -1)
            {
                if(!HPNetSDK.HPNet_StopDownloadFile(m_iDownloadHandle))
                {
                    if (HPNetSDK.HPNet_GetLastError() != 5)
                    {
                        string strTmp = "HPNet_StopDownloadFile failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                        HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                        return;
                    }
                }

                download.m_bw.Close();
                download.m_file.Close();
                download.m_bw = null;
                download.m_file = null;

                m_iDownloadHandle = -1;
                HPNetSDKDemo.sdkdemo.printLogInfo("Download stopped succ.");

                btnDownLoadStart.Enabled = true;
                btnDownLoadStop.Enabled = false;
            }
        }
    }
}
