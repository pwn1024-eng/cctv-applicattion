using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Drawing;
using System.Data;
using System.Linq;
using System.Text;
using System.IO;
using System.Windows.Forms;
using HPNetSDKDemo.pubilc;

namespace HPNetSDKDemo
{
    public partial class VoiceTalkStreamTransport : UserControl
    {
        private int m_voicetalkNum = 0;
        private static List<VoiceTalkStreamTransportInstance> m_listVoiceTalkInstance = new List<VoiceTalkStreamTransportInstance>();
        public VoiceTalkStreamTransport()
        {
            InitializeComponent();
        }

        public void clear()
        {
            dev_serial_input.Clear();
        }

        private void Voicetalk_Load(object sender, EventArgs e)
        {
            groupBox_PreConfig.Controls.Clear();
            button_start_voicetalk.Enabled = true;
            button_stop_voicetalk.Enabled = false;
            button_send_stream.Enabled = false;
        }

        private void button_start_voice_talk_Click(object sender, EventArgs e)
        {
            string strTmp;
            string strDevSerial = "";
            int iChannelNo = -1;

            strDevSerial = dev_serial_input.Text;

            if ("" == strDevSerial)
            {
                strTmp = "Device serial not exist, start voice talk failed!";
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return;
            }
            iChannelNo = int.Parse(channelNoBox.Text);
            if (iChannelNo < 0)
            {
                strTmp = "Please input valid channel no!";
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return;
            }


            var voiceInstance = new VoiceTalkStreamTransportInstance();
            if (voiceInstance.startVoiceTalkStreamTransport(strDevSerial, iChannelNo))
            {
                m_listVoiceTalkInstance.Add(voiceInstance);
            }
            
            button_stop_voicetalk.Enabled = true;
            button_send_stream.Enabled = true;
            button_start_voicetalk.Enabled = false;
            
        }

        private void button_stop_voicetalk_Click(object sender, EventArgs e)
        {
            for (int i = 0; i < m_listVoiceTalkInstance.Count; ++i)
            {
                if (!m_listVoiceTalkInstance[i].stopVoiceTalkStreamTransport())
                {
                    continue;
                }
            }

            button_start_voicetalk.Enabled = true;
            button_stop_voicetalk.Enabled = false;
            button_send_stream.Enabled = false;
        }

        private void button_send_stream_Click(object sender, EventArgs e)
        {
            for (int i = 0; i < m_listVoiceTalkInstance.Count; ++i)
            {
                if (m_listVoiceTalkInstance[i].m_iHandle < 0 || !m_listVoiceTalkInstance[i].sendStream())
                {
                    continue;
                }
            }
        }

        public partial class VoiceTalkStreamTransportInstance
        {
            public int m_iHandle = -1;
            public int m_iStreamType = -1;
            public int m_iInstanceNum = -1;
            public static Dictionary<int, int> m_handleMap = new Dictionary<int, int>();
            private static VoiceTalkStreamTransportCallBack fnVOICETALK_CB_Func = new VoiceTalkStreamTransportCallBack(fnVoiceTalkMsgCallBack);
            static private int m_iInstanceCount = 0;

            public VoiceTalkStreamTransportInstance()
            {
                m_iInstanceNum = ++m_iInstanceCount;
            }

            public static void fnVoiceTalkMsgCallBack(int iVoiceTalkHandle, int iType, int iSubType, IntPtr pData, int iLen, IntPtr pUser)
            {
                string strTmp;
                if (1 == iType && 18 == iSubType)
                {
                    //INS_VOICETALK_EXCEPTION
                    strTmp = "VoiceTalk exception. Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                    //HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                }
                else if (0 == iType && 2 == iSubType)
                {
                    // NET_DVR_STREAMDATA
                    strTmp = "VoiceTalk stream resive. size = " + iLen.ToString();
                    //HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                }
                return;
            }

            public bool startVoiceTalkStreamTransport(string szDevSerial, int iChannelNo)
            {
                string strTmp;
                HPNet_VOICETALK_STREAMTRANS_PARAM struParam = new HPNet_VOICETALK_STREAMTRANS_PARAM();
                struParam.pCallBack = fnVOICETALK_CB_Func;
                struParam.iChannelNo = iChannelNo;
                int pUser = 1;
                m_iStreamType = -1;
                m_iHandle = HPNetSDK.HPNet_StartVoiceTalkStreamTransport(szDevSerial, ref struParam, (IntPtr)pUser, ref m_iStreamType);
                if (-1 == m_iHandle)
                {
                    strTmp = "HPNet_StartVoiceTalkStreamTransport failed. Error code = " + HPNetSDK.HPNet_GetLastError().ToString() + " szDevSerial = " + szDevSerial;
                    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                    return false;
                }

                lock (m_handleMap)
                {
                    if (m_handleMap.Keys.Contains(m_iInstanceNum))
                    {
                        m_handleMap.Remove(m_iInstanceNum);
                    }
                    m_handleMap.Add(m_iInstanceNum, m_iHandle);
                }
                strTmp = "HPNet_StartVoiceTalkStreamTransport start success! VoiceTalk handle =" + m_iHandle.ToString();
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return true;
            }

            public bool stopVoiceTalkStreamTransport()
            {
                string strTmp;
                if (-1 == m_iHandle)
                {
                    strTmp = "VoiceTalk stream transport has stopped";
                    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                    return false;
                }

                lock (m_handleMap)
                {
                    if (m_handleMap.Keys.Contains(m_iInstanceNum))
                    {
                        m_handleMap.Remove(m_iInstanceNum);
                    }
                }

                strTmp = "Stop voicetalk stream transport handle = " + m_iHandle.ToString();
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                if (!HPNetSDK.HPNet_StopVoiceTalkStreamTransport(m_iHandle))
                {
                    if (HPNetSDK.HPNet_GetLastError() != 5)
                    {
                        strTmp = "HPNet_StopVoiceTalkStreamTransport failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                        HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                        return false;
                    }
                }
                m_iHandle = -1;
                strTmp = "Stop voicetalk stream transport success!";
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return true;
            }

            public bool sendStream()
            {
                string strTmp;
                if (-1 == m_iHandle)
                {
                    strTmp = "Start voiceTalk stream transport first!";
                    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                    return false;
                }
                strTmp = "Send stream handle = " + m_iHandle.ToString();
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                var byData = new byte[160];

                // The data send to HPNet_SendVoiceTalkStreamData should be a frame of audio data which is encoded with the same coding scheme return by last param of HPNet_StartVoiceTalkStreamTransport
                // Those code show how to send a frame data which is encoded with the G711a or G711u to device;
                try
                {
                    BinaryReader br = new BinaryReader(new FileStream("E:\\G711test",
                                FileMode.Open));

                    while (br.BaseStream.Position < br.BaseStream.Length)
                    {
                        byData = br.ReadBytes(160);

                        if (!HPNetSDK.HPNet_SendVoiceTalkStreamData(m_iHandle, byData, 160))
                        {
                            if (HPNetSDK.HPNet_GetLastError() != 5)
                            {
                                strTmp = "HPNet_SendVoiceTalkStreamData failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                                return false;
                            }
                        }
                    }
                    br.Close();
                }
                catch (System.Exception ex)
                {
                    return true;
                }

                return true;
            }
        }
    }
}
