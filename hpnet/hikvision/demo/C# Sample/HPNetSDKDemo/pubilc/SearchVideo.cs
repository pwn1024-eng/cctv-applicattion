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
using Newtonsoft.Json;
using System.Threading;

namespace HPNetSDKDemo.pubilc
{
    public partial class SearchVideo : UserControl
    {

        private string m_deviceSerial = "";
        private Int32 m_channelNo = -1;
        private static SearchFileCallBack fnSearch_CB_Func = new SearchFileCallBack(fnSearchCallBack);
        private static Int32 m_searchHandle = -1;
        private static Semaphore m_sem = new Semaphore(0, 1);
        private static List<SearchFileListItem> m_searchFileList = new List<SearchFileListItem>();
        public DownloadTime downloadTime = new DownloadTime(); 
        private bool m_bDownload = false;
        private List<PlaybackTime> m_SelectPlaybackTimeList = new List<PlaybackTime>();

        public SearchVideo()
        {
            InitializeComponent();
        }

        private void Search_Load(object sender, EventArgs e)
        {
            
        }

        public String getDeviceSerial()
        {
            return m_deviceSerial;
        }

        public void setDownloadEnable(bool bDownload)
        {
            m_bDownload = bDownload;
        }

        public void getSelectPlaybackTimeList(ref List<PlaybackTime> playbackTimeList)
        {
            playbackTimeList = m_SelectPlaybackTimeList;
        }

        public void getStartTime(ref string strStartTime)
        {
            getFormatTime(ref strStartTime, DateTime.Parse(dateTimePickerDateStart.Text), DateTime.Parse(dateTimePickerTimeStart.Text));
        }

        public void getEndTime(ref string strEndTime)
        {
            getFormatTime(ref strEndTime, DateTime.Parse(dateTimePickerEndDate.Text), DateTime.Parse(dateTimePickerEndTime.Text));
        }

        private void getFormatTime(ref string formatString, DateTime date, DateTime time)
        {
            formatString = string.Format("{0:D4}-{1:D2}-{2:D2} {3:D2}:{4:D2}:{5:D2}", date.Year, date.Month, date.Day, time.Hour, time.Minute, time.Second);
        }

        public void searchVideoClear()
        {
            listSecSearchResult.Items.Clear();
            deviceSerialBox.Clear();
            textBoxChannelNo.Clear();
            downloadTime.clearDownloadTime();
            m_SelectPlaybackTimeList.Clear();
        }

        public void setInitParam()
        {
            textBoxChannelNo.Text = "1";
        }

        public void getDeviceChannelNo(ref int iChannelNo)
        {
            if ("" == textBoxChannelNo.Text)
            {
                string strTmp = "Device channel is null, please fill in an effective channel!";
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                iChannelNo = -1;
                return;
            }
            iChannelNo = int.Parse(textBoxChannelNo.Text);
        }

        private void search_button_Click(object sender, EventArgs e)
        {
            m_searchFileList.Clear();
            string strTmp = "";
            m_deviceSerial = deviceSerialBox.Text;
            if ("" == m_deviceSerial)
            {
                strTmp = "Device serial is null!";
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return;
            }
            getDeviceChannelNo(ref m_channelNo);
            if (-1 == m_channelNo)
            {
                strTmp = "Device channel is null!";
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return;
            }
            listSecSearchResult.Items.Clear();
            HPNet_SEARCH_PARAM struParam = new HPNet_SEARCH_PARAM();
            struParam.iChannelNo = m_channelNo;
            string strStartTime = "";
            string strEndTime = "";
            getStartTime(ref strStartTime);
            getEndTime(ref strEndTime);
            struParam.szStartTime = strStartTime;
            struParam.szStopTime = strEndTime;
            struParam.iRecordType = 0;
            struParam.pCallBack = fnSearch_CB_Func;
            Int32 iRet = HPNetSDK.HPNet_StartSearchFile(m_deviceSerial, ref struParam, this.Handle);
            if(-1 == iRet)
            {
                strTmp = "HPNet_StartSearchFile failed. error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return;
            }
            m_searchHandle = iRet;
            strTmp = "HPNet_StartSearchFile start success! Waitting search result..., handle = " + iRet.ToString();
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            //if(m_sem.WaitOne(30000))
            //{
            strTmp = "Search success!";
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            if (0 == m_searchFileList.Count)
            {
                strTmp = "This channel has no file!";
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return;
            }
            addFileListlList(ref m_searchFileList);
            //}
            //else
            //{
            //    strTmp = "Search timeout!";
            //    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            //}
            if (!HPNetSDK.HPNet_StopSearchFile(m_searchHandle))
            {
                strTmp = "HPNet_StopSearchFile failed. error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            }
            else
            {
                strTmp = "HPNet_StopSearchFile success!";
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            }
        }

        public static void fnSearchCallBack(int iSearchHandle, int iType, IntPtr pData, int iLen, IntPtr pUser)
        {
            if((int)MessageType.INS_RECORD_FILE == iType)
            {
                if(null == pData)
                {
                    return;
                }

                if(iLen <= 0)
                {
                    return;
                }

                byte[] ctemp = new byte[iLen];
                Marshal.Copy(pData, ctemp, 0, iLen);
                string strOut = Encoding.ASCII.GetString(ctemp);

                SearchFileRoot rsp = JsonConvert.DeserializeObject<SearchFileRoot>(strOut);
                if (rsp != null && rsp.FileSize > 0)
                {
                    for (int i = 0; i < rsp.FileList.Count; i++)
                    {
                        m_searchFileList.Add(rsp.FileList[i]);
                    }
                }
            }
            else
            {
                return;
            }
            //m_sem.Release();
            return;
        }

        private void addFileListlList(ref List<SearchFileListItem> m_searchFileList)
        {
            listSecSearchResult.BeginUpdate();
            for (int j = 0; j < m_searchFileList.Count; ++j)
            {
                ListViewItem row = new ListViewItem();
                row.SubItems.Add(m_searchFileList[j].StartTime);
                row.SubItems.Add(m_searchFileList[j].EndTime);

                if (0 == m_searchFileList[j].Crypt)
                {
                    row.SubItems.Add("Yes");
                }
                else if (1 == m_searchFileList[j].Crypt)
                {
                    row.SubItems.Add("No");
                }
                else
                {
                    row.SubItems.Add("Unknown");
                }
                
                listSecSearchResult.Items.Insert(listSecSearchResult.Items.Count, row);
            }
            listSecSearchResult.EndUpdate();
        }

        private void listSecSearchResult_ItemChecked(object sender, ItemCheckedEventArgs e)
        {
            if (e.Item.Checked)
            {
                if(m_bDownload)
                {
                    e.Item.Selected = e.Item.Checked;
                    foreach (ListViewItem item in this.listSecSearchResult.CheckedItems)
                    {
                        if (item != e.Item)
                        {
                            item.Checked = false;
                        }
                    }
                    downloadTime.setDownload(m_searchFileList[e.Item.Index].StartTime, m_searchFileList[e.Item.Index].EndTime);
                }
                else
                {
                    e.Item.Selected = e.Item.Checked;
                    if (m_SelectPlaybackTimeList.Count >= 4)
                    {
                        e.Item.Checked = false;
                        string strTmp = "A maximum of 4 videos can be selected!";
                        HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                        return;
                    }

                    PlaybackTime time = new PlaybackTime();
                    time.startTime = m_searchFileList[e.Item.Index].StartTime;
                    time.endTime = m_searchFileList[e.Item.Index].EndTime;
                    m_SelectPlaybackTimeList.Add(time);
                }
            }
            else
            {
                if(m_bDownload)
                {
                    string startTime = string.Empty;
                    string endTime = string.Empty;
                    downloadTime.getDownloadTime(ref startTime, ref endTime);
                    if(!(string.IsNullOrEmpty(startTime) && string.IsNullOrEmpty(endTime)))
                    {
                        downloadTime.clearDownloadTime();
                    }
                }
                else
                {
                    if (0 == m_SelectPlaybackTimeList.Count)
                    {
                        return;
                    }

                    string startTime = m_searchFileList[e.Item.Index].StartTime;
                    string endTime = m_searchFileList[e.Item.Index].EndTime;
                    foreach (var item in m_SelectPlaybackTimeList)
                    {
                        if (item.startTime == startTime && item.endTime == endTime)
                        {
                            m_SelectPlaybackTimeList.Remove(item);
                            return;
                        }
                    }
                }
            }
        }

        public void lockSearchVideoResource()
        {
            listSecSearchResult.Enabled = false;
            dateTimePickerDateStart.Enabled = false;
            dateTimePickerTimeStart.Enabled = false;
            dateTimePickerEndDate.Enabled = false;
            dateTimePickerEndTime.Enabled = false;
            search_button.Enabled = false;
            textBoxChannelNo.Enabled = false;
            deviceSerialBox.Enabled = false;
        }

        public void unlockSearchVideoResource()
        {
            listSecSearchResult.Enabled = true;
            dateTimePickerDateStart.Enabled = true;
            dateTimePickerTimeStart.Enabled = true;
            dateTimePickerEndDate.Enabled = true;
            dateTimePickerEndTime.Enabled = true;
            search_button.Enabled = true;
            textBoxChannelNo.Enabled = true;
            deviceSerialBox.Enabled = true;
        }

        private void deviceSerialBox_TextChanged(object sender, EventArgs e)
        {
            m_deviceSerial = deviceSerialBox.Text;
        }
    }
}
