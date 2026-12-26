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
using System.Threading;

using static HPNetSDKDemo.PlayCtrl;

namespace HPNetSDKDemo
{
    public partial class Preview : UserControl
    {
        public ChannelInput m_channelList;
        private bool m_previewIsStarted = false;
        private bool m_bopenSound = false;
        private bool m_bVoiceTalkIsStarted = false;
        private static List<PreviewInstance> m_listPreviewInstance = new List<PreviewInstance>();
        private VoioceTalkInstance m_voicetalkInstance = null;
        private List<System.Windows.Forms.Panel> m_listPanel = new List<System.Windows.Forms.Panel>();
        private bool bPanel1Max = false;
        private bool bPane12Max = false;
        private bool bPane13Max = false;
        private bool bPane14Max = false;
        private int m_selectPanel = 0;
        private int m_previewNum = 0;

        private Color panelBorderColor = Color.Black;
        private int wigth = 0;

        public Preview()
        {
            InitializeComponent();

            m_channelList = new ChannelInput();
        }

        private void Preview_Load(object sender, EventArgs e)
        {
            groupBox_PreConfig.Controls.Clear();
            groupBox_PreConfig.Controls.Add(m_channelList);
        }

        public void closePriviewSource()
        {
            if(m_previewIsStarted)
            {
                for (int i = 0; i < m_listPreviewInstance.Count; ++i)
                {
                    if (!m_listPreviewInstance[i].stopPreview())
                    {
                        return;
                    }
                    m_listPreviewInstance[i].m_iHandle = -1;
                }
                panel_review5.Visible = true;
                PreviewInstance.m_handleMap.Clear();
                PreviewInstance.m_fileHandleMap.Clear();
                PreviewInstance.m_fileNameMap.Clear();
                m_listPreviewInstance.Clear();
                m_previewIsStarted = false;

                comboBox_SaveStream.Enabled = true;
                button_start_preview.Text = "Start Live View";

                m_bopenSound = false;
                button_sound.Text = "Audio On";
            }
        }


        private void button_start_preview_Click(object sender, EventArgs e)
        {
            string strTmp;
            //get selected device 
            string strDevSerial = "";
            int iChannelNo = -1;
            m_selectPanel = 0;
            panel1.BorderStyle = System.Windows.Forms.BorderStyle.None;
            panel2.BorderStyle = System.Windows.Forms.BorderStyle.None;
            panel3.BorderStyle = System.Windows.Forms.BorderStyle.None;
            panel4.BorderStyle = System.Windows.Forms.BorderStyle.None;
            panelBorderColor = Color.Black;
            wigth = 0;
            panel1.Invalidate();
            panel1.Update();
            panel2.Invalidate();
            panel2.Update();
            panel4.Invalidate();
            panel4.Update();
            panel3.Invalidate();
            panel3.Update();
            if (!m_previewIsStarted)
            {
                strDevSerial = dev_serial_input.Text.ToString();
                m_listPreviewInstance.Clear();
                m_listPanel.Clear();
                List<int> selectChannelList = null;
                m_channelList.GetChannelNo(ref selectChannelList);
                selectChannelList.Sort();
                //start preview
                if ("" == strDevSerial)
                {
                    strTmp = "Device serial not exist, start preview failed!";
                    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                    return;
                }
                m_previewNum = selectChannelList.Count;
                if (1 == m_previewNum)
                {
                    panel_review5.Visible = true;
                }
                else if (1 < m_previewNum && m_previewNum <= 4)
                {
                    panel_review5.Visible = false;
                    m_listPanel.Add(panel_review1);
                    m_listPanel.Add(panel_review2);
                    m_listPanel.Add(panel_review3);
                    m_listPanel.Add(panel_review4);
                }
                else if (1 > m_previewNum)
                {
                    strTmp = "Please select at least one channel!";
                    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                    return;
                }
                else if (4 < m_previewNum)
                {
                    strTmp = "No more then 4 channels!";
                    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                    return;
                }

                var saveFile = comboBox_SaveStream.Text;
                bool bSaveFile = false;
                if("Yes" == saveFile)
                {
                    bSaveFile = true;
                }

                for (int i = 0; i < m_previewNum; ++i)
                {
                    var previewInstance = new PreviewInstance();
                    if (1 == m_previewNum)
                    {
                        previewInstance.m_previewWnd = (int)this.panel_review5.Handle;
                        iChannelNo = selectChannelList[0];
                    }
                    else
                    {
                        previewInstance.m_previewWnd = (int)this.m_listPanel[i].Handle;
                        iChannelNo = selectChannelList[i];

                    }
                    if (!previewInstance.startPreview(strDevSerial, iChannelNo, textVideoKey.Text.ToString(),bSaveFile))
                    {
                        continue;
                    }
                    else
                    {
                        m_listPreviewInstance.Add(previewInstance);
                    }
                }
                m_previewIsStarted = true;
                comboBox_SaveStream.Enabled = false;
                button_start_preview.Text = "Stop Live View";
            }
            else
            {
                for (int i = 0; i < m_listPreviewInstance.Count; ++i)
                {
                    if (!m_listPreviewInstance[i].stopPreview())
                    {
                        return;
                    }
                    m_listPreviewInstance[i].m_iHandle = -1;
                }
                panel_review5.Visible = true;
                PreviewInstance.m_handleMap.Clear();
                PreviewInstance.m_fileHandleMap.Clear();
                PreviewInstance.m_fileNameMap.Clear();
                m_listPreviewInstance.Clear();
                m_previewIsStarted = false;
                comboBox_SaveStream.Enabled = true;
                button_start_preview.Text = "Start Live View";

                m_bopenSound = false;
                button_sound.Text = "Audio On";
            }
        }

        private void panel_review1_DoubleClick(object sender, EventArgs e)
        {
            if (!bPanel1Max)
            {
                panel1.Visible = true;
                panel1.Location = new Point(3, 3);
                panel1.Size = new Size(334, 268);
                panel2.Visible = false;
                panel3.Visible = false;
                panel4.Visible = false;

                panel_review5.Visible = false;
                panel_review2.Visible = false;
                panel_review3.Visible = false;
                panel_review4.Visible = false;
                panel_review1.Location = new Point(0, 0);
                panel_review1.Size = new Size(334, 268);
                panel_review1.Visible = true;
                bPanel1Max = true;
            }
            else
            {
                panel_review5.Visible = false;
                panel_review2.Visible = true;
                panel_review3.Visible = true;
                panel_review4.Visible = true;
                panel_review1.Location = new Point(2, 2);
                panel_review1.Size = new Size(164, 128);
                panel_review1.Visible = true;
                bPanel1Max = false;

                panel1.Visible = true;
                panel1.Location = new Point(1, 9);
                panel1.Size = new Size(170, 134);
                panel2.Visible = true;
                panel3.Visible = true;
                panel4.Visible = true;
                panel1.BorderStyle = System.Windows.Forms.BorderStyle.FixedSingle;
                panelBorderColor = Color.Red;
                wigth = 2;
                panel1.Invalidate();
                panel1.Update();
                panelBorderColor = Color.Black;
                wigth = 0;
                panel2.Invalidate();
                panel2.Update();
                panel4.Invalidate();
                panel4.Update();
                panel3.Invalidate();
                panel3.Update();
            }
        }

        private void panel_review2_DoubleClick(object sender, EventArgs e)
        {
            if (!bPane12Max)
            {
                panel1.Visible = false;
                panel2.Visible = true;
                panel2.Location = new Point(3, 3);
                panel2.Size = new Size(334, 268);
                panel3.Visible = false;
                panel4.Visible = false;

                panel_review5.Visible = false;
                panel_review1.Visible = false;
                panel_review3.Visible = false;
                panel_review4.Visible = false;
                panel_review2.Location = new Point(0, 0);
                panel_review2.Size = new Size(334, 268);
                panel_review2.Visible = true;
                bPane12Max = true;
            }
            else
            {
                panel_review5.Visible = false;
                panel_review1.Visible = true;
                panel_review3.Visible = true;
                panel_review4.Visible = true;
                panel_review2.Location = new Point(2, 2);
                panel_review2.Size = new Size(164, 128);
                panel_review2.Visible = true;
                bPane12Max = false;

                panel1.Visible = true;
                panel2.Visible = true;
                panel2.Location = new Point(171, 9);
                panel2.Size = new Size(170, 134);
                panel3.Visible = true;
                panel4.Visible = true;
                panel2.BorderStyle = System.Windows.Forms.BorderStyle.FixedSingle;
                panelBorderColor = Color.Red;
                wigth = 2;
                panel2.Invalidate();
                panel2.Update();
                panelBorderColor = Color.Black;
                wigth = 0;
                panel1.Invalidate();
                panel1.Update();
                panel4.Invalidate();
                panel4.Update();
                panel3.Invalidate();
                panel3.Update();
            }
        }

        private void panel_review3_DoubleClick(object sender, EventArgs e)
        {
            if (!bPane13Max)
            {
                panel1.Visible = false;
                panel2.Visible = false;
                panel3.Visible = true;
                panel3.Location = new Point(3, 3);
                panel3.Size = new Size(334, 268);
                panel4.Visible = false;

                panel_review5.Visible = false;
                panel_review1.Visible = false;
                panel_review2.Visible = false;
                panel_review4.Visible = false;
                panel_review3.Location = new Point(0, 0);
                panel_review3.Size = new Size(334, 268);
                panel_review3.Visible = true;
                bPane13Max = true;
            }
            else
            {
                panel_review5.Visible = false;
                panel_review1.Visible = true;
                panel_review2.Visible = true;
                panel_review4.Visible = true;
                panel_review3.Location = new Point(2, 2);
                panel_review3.Size = new Size(164, 128);
                panel_review3.Visible = true;
                bPane13Max = false;

                panel1.Visible = true;
                panel2.Visible = true;
                panel3.Visible = true;
                panel3.Location = new Point(1, 143);
                panel3.Size = new Size(170, 134);
                panel4.Visible = true;
                panel3.BorderStyle = System.Windows.Forms.BorderStyle.FixedSingle;
                panelBorderColor = Color.Red;
                wigth = 2;
                panel3.Invalidate();
                panel3.Update();
                panelBorderColor = Color.Black;
                wigth = 0;
                panel1.Invalidate();
                panel1.Update();
                panel2.Invalidate();
                panel2.Update();
                panel4.Invalidate();
                panel4.Update();
            }
        }

        private void panel_review4_DoubleClick(object sender, EventArgs e)
        {
            if (!bPane14Max)
            {
                panel1.Visible = false;
                panel2.Visible = false;
                panel3.Visible = false;
                panel4.Visible = true;
                panel4.Location = new Point(3, 3);
                panel4.Size = new Size(334, 268);

                panel_review5.Visible = false;
                panel_review1.Visible = false;
                panel_review2.Visible = false;
                panel_review3.Visible = false;
                panel_review4.Location = new Point(0, 0);
                panel_review4.Size = new Size(334, 268);
                panel_review4.Visible = true;
                bPane14Max = true;
            }
            else
            {
                panel_review5.Visible = false;
                panel_review1.Visible = true;
                panel_review2.Visible = true;
                panel_review3.Visible = true;
                panel_review4.Location = new Point(2, 2);
                panel_review4.Size = new Size(164, 128);
                panel_review4.Visible = true;
                bPane14Max = false;

                panel1.Visible = true;
                panel2.Visible = true;
                panel3.Visible = true;
                panel4.Visible = true;
                panel4.Location = new Point(171, 143);
                panel4.Size = new Size(170, 134);
                panel4.BorderStyle = System.Windows.Forms.BorderStyle.FixedSingle;
                panelBorderColor = Color.Red;
                wigth = 2;
                panel4.Invalidate();
                panel4.Update();
                panelBorderColor = Color.Black;
                wigth = 0;
                panel1.Invalidate();
                panel1.Update();
                panel2.Invalidate();
                panel2.Update();
                panel3.Invalidate();
                panel3.Update();
            }
        }

        private void panel_review1_Click(object sender, EventArgs e)
        {
            m_selectPanel = 1;
            panel1.BorderStyle = System.Windows.Forms.BorderStyle.FixedSingle;
            panel2.BorderStyle = System.Windows.Forms.BorderStyle.None;
            panel3.BorderStyle = System.Windows.Forms.BorderStyle.None;
            panel4.BorderStyle = System.Windows.Forms.BorderStyle.None;

            panelBorderColor = Color.Red;
            wigth = 2;
            panel1.Invalidate();
            panel1.Update();
            panelBorderColor = Color.Black;
            wigth = 0;
            panel2.Invalidate();
            panel2.Update();
            panel4.Invalidate();
            panel4.Update();
            panel3.Invalidate();
            panel3.Update();
        }

        private void panel_review2_Click(object sender, EventArgs e)
        {
            m_selectPanel = 2;
            panel1.BorderStyle = System.Windows.Forms.BorderStyle.None;
            panel2.BorderStyle = System.Windows.Forms.BorderStyle.FixedSingle;
            panel3.BorderStyle = System.Windows.Forms.BorderStyle.None;
            panel4.BorderStyle = System.Windows.Forms.BorderStyle.None;

            panelBorderColor = Color.Red;
            wigth = 2;
            panel2.Invalidate();
            panel2.Update();
            panelBorderColor = Color.Black;
            wigth = 0;
            panel1.Invalidate();
            panel1.Update();
            panel4.Invalidate();
            panel4.Update();
            panel3.Invalidate();
            panel3.Update();
        }

        private void panel_review3_Click(object sender, EventArgs e)
        {
            m_selectPanel = 3;
            panel1.BorderStyle = System.Windows.Forms.BorderStyle.None;
            panel2.BorderStyle = System.Windows.Forms.BorderStyle.None;
            panel3.BorderStyle = System.Windows.Forms.BorderStyle.FixedSingle;
            panel4.BorderStyle = System.Windows.Forms.BorderStyle.None;

            panelBorderColor = Color.Red;
            wigth = 2;
            panel3.Invalidate();
            panel3.Update();
            panelBorderColor = Color.Black;
            wigth = 0;
            panel1.Invalidate();
            panel1.Update();
            panel2.Invalidate();
            panel2.Update();
            panel4.Invalidate();
            panel4.Update();
        }

        private void panel_review4_Click(object sender, EventArgs e)
        {
            m_selectPanel = 4;
            panel1.BorderStyle = System.Windows.Forms.BorderStyle.None;
            panel2.BorderStyle = System.Windows.Forms.BorderStyle.None;
            panel3.BorderStyle = System.Windows.Forms.BorderStyle.None;
            panel4.BorderStyle = System.Windows.Forms.BorderStyle.FixedSingle;

            panelBorderColor = Color.Red;
            wigth = 2;
            panel4.Invalidate();
            panel4.Update();
            panelBorderColor = Color.Black;
            wigth = 0;
            panel1.Invalidate();
            panel1.Update();
            panel2.Invalidate();
            panel2.Update();
            panel3.Invalidate();
            panel3.Update();
        }

        private void panel_review5_Click(object sender, EventArgs e)
        {
            m_selectPanel = 5;
        }

        private void button_sound_Click(object sender, EventArgs e)
        {

            if (!m_previewIsStarted)
            {
                m_bopenSound = false;
                button_sound.Text = "Audio On";
                return;
            }
            if (1 == m_previewNum)
            {
                if(!m_bopenSound)
                {
                    if(!m_listPreviewInstance[0].openPreviewSound())
                    {
                        return;
                    }
                    m_bopenSound = true;
                    button_sound.Text = "Audio Off";
                }
                else
                {
                    if (!m_listPreviewInstance[0].closePreviewSound())
                    {
                        return;
                    }
                    m_bopenSound = false;
                    button_sound.Text = "Audio On";
                }
            }
            else if (1 < m_previewNum && m_previewNum <= 4)
            {
                System.Windows.Forms.Panel selectPanel = panel_review5;
                if (0 == m_selectPanel)
                {
                    return;
                }
                else if(1 == m_selectPanel)
                {
                    selectPanel = panel_review1;
                }
                else if (2 == m_selectPanel)
                {
                    selectPanel = panel_review2;
                }
                else if (3 == m_selectPanel)
                {
                    selectPanel = panel_review3;
                }
                else if (4 == m_selectPanel)
                {
                    selectPanel = panel_review4;
                }
                else if (5 == m_selectPanel)
                {
                    selectPanel = panel_review5;
                }
                else
                {
                    return;
                }
                if (!m_bopenSound)
                {
                    for(int i = 0; i < m_listPreviewInstance.Count; ++i)
                    {
                        if (m_listPreviewInstance[i].m_previewWnd == (int)selectPanel.Handle)
                        {
                            if (!m_listPreviewInstance[i].openPreviewSound())
                            {
                                return;
                            }
                            m_bopenSound = true;
                            button_sound.Text = "Audio Off";
                        }
                    }
                }
                else
                {
                    for (int i = 0; i < m_listPreviewInstance.Count; ++i)
                    {
                        if (m_listPreviewInstance[i].m_previewWnd == (int)selectPanel.Handle)
                        {
                            if (!m_listPreviewInstance[i].closePreviewSound())
                            {
                                return;
                            }
                            m_bopenSound = false;
                            button_sound.Text = "Audio On";
                        }
                    }
                }
            }
        }

        private void panel1_Paint(object sender, PaintEventArgs e)
        {
            ControlPaint.DrawBorder(e.Graphics,
                this.panel1.ClientRectangle,
                panelBorderColor, wigth, ButtonBorderStyle.Solid,
                panelBorderColor, wigth, ButtonBorderStyle.Solid,
                panelBorderColor, wigth, ButtonBorderStyle.Solid,
                panelBorderColor, wigth, ButtonBorderStyle.Solid);
        }

        private void panel2_Paint(object sender, PaintEventArgs e)
        {
            ControlPaint.DrawBorder(e.Graphics,
                this.panel2.ClientRectangle,
                panelBorderColor, wigth, ButtonBorderStyle.Solid,
                panelBorderColor, wigth, ButtonBorderStyle.Solid,
                panelBorderColor, wigth, ButtonBorderStyle.Solid,
                panelBorderColor, wigth, ButtonBorderStyle.Solid);
        }

        private void panel3_Paint(object sender, PaintEventArgs e)
        {
            ControlPaint.DrawBorder(e.Graphics,
                this.panel3.ClientRectangle,
                panelBorderColor, wigth, ButtonBorderStyle.Solid,
                panelBorderColor, wigth, ButtonBorderStyle.Solid,
                panelBorderColor, wigth, ButtonBorderStyle.Solid,
                panelBorderColor, wigth, ButtonBorderStyle.Solid);
        }

        private void panel4_Paint(object sender, PaintEventArgs e)
        {
            ControlPaint.DrawBorder(e.Graphics,
                this.panel4.ClientRectangle,
                panelBorderColor, wigth, ButtonBorderStyle.Solid,
                panelBorderColor, wigth, ButtonBorderStyle.Solid,
                panelBorderColor, wigth, ButtonBorderStyle.Solid,
                panelBorderColor, wigth, ButtonBorderStyle.Solid);
        }

        private void button_voicetalk_Click(object sender, EventArgs e)
        {
            string strTmp;
            string strDevSerial = "";
            int iChannelNo = -1;
            int iVoiceTalkNum = 0;

            if (!m_bVoiceTalkIsStarted)
            {
                strDevSerial = dev_serial_input.Text.ToString();
                m_listPanel.Clear();
                List<int> selectChannelList = null;
                m_channelList.GetChannelNo(ref selectChannelList);
                selectChannelList.Sort();
                //start voice talk
                if ("" == strDevSerial)
                {
                    strTmp = "Device serial not exist, start voicetalk failed!";
                    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                    return;
                }
                iVoiceTalkNum = selectChannelList.Count;
                if (1 < iVoiceTalkNum)
                {
                    strTmp = "A maximum of 1 channel can be selected!";
                    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                    return;
                }
                else if(0 > iVoiceTalkNum)
                {
                    strTmp = "Please select at least one channel!";
                    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                    return;
                }

                m_voicetalkInstance = new VoioceTalkInstance();
                iChannelNo = selectChannelList[0];
                if (!m_voicetalkInstance.startVoiceTalk(strDevSerial, iChannelNo))
                {
                    return;
                }
                m_bVoiceTalkIsStarted = true;
                button_voicetalk.Text = "Stop Voice Talk";
            }
            else
            {
                if (!m_voicetalkInstance.stopVoiceTalk())
                {
                    return;
                }
                m_voicetalkInstance = null;
                m_bVoiceTalkIsStarted = false;
                button_voicetalk.Text = "Start Voice Talk";
            }
        }
		
		//public void button_manualSnap_Click(object sender, EventArgs e)
  //      {
  //          if (!m_previewIsStarted)
  //          {
  //              button_manualSnap.Text = "Manual Snap";
  //              return;
  //          }
  //          else if (m_previewNum <= 4)
  //          {
  //              m_listPreviewInstance[0].manualSnap();
  //          }
  //          else if(!m_listPreviewInstance[0].manualSnap()) //manual snap
  //          {
  //              int errorCode = HPNetSDK.HPNet_GetLastError();
  //              string strTmp = "Manual snap failed! Error code = " + errorCode.ToString();
  //              HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);

  //          }
  //      }
		
  //      public void button_zoomIn_Click(object sender, EventArgs e)
  //      {
  //          if (!m_previewIsStarted)
  //          {
  //              button_zoomIn.Text = "Zoom In";
  //              return;
  //          }

  //          // ratio
  //          Rectangle originRect = new Rectangle(0, 0, pWidth, pHeight);

  //          Rectangle targetRect = new Rectangle(0, 0, pWidth /4, pHeight /4);

  //          if (m_previewNum <= 4)
  //          {
  //              m_listPreviewInstance[0].zoomIn(originRect,targetRect);// Zoom In
  //          }
  //          else if (!m_listPreviewInstance[0].zoomIn(originRect,targetRect)) 
  //          {
  //              int errorCode = HPNetSDK.HPNet_GetLastError();
  //              string strTmp = "ZoomIn failed! Error code = " + errorCode.ToString();
  //              HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
  //          }
  //      }
    }

    public partial class PreviewInstance
    {
        public int m_previewWnd = -1;
        private static PreviewCallBack fnPREVIEW_CB_Func = new PreviewCallBack(fnPreviewCallBack);
        public int m_iHandle = -1;
        public static Dictionary<int, int> m_handleMap = new Dictionary<int, int>();
        public static Dictionary<int, System.IO.BinaryWriter> m_fileHandleMap = new Dictionary<int, System.IO.BinaryWriter>();
        public static Dictionary<int, string> m_fileNameMap = new Dictionary<int, string>();
        private static bool m_bsavefile = false;

        public bool startPreview(string szDevSerial, int iChannelNo, string strVoideKey, bool bSaveFile)
        {
            string strTmp;
            m_bsavefile = bSaveFile;
            HPNet_PREVIEW_PARAM struParam = new HPNet_PREVIEW_PARAM();
            int i = 0;
            struParam.hPlayWnd = (IntPtr)i;
            struParam.iStreamType = 0;
            struParam.pDataCallBack = fnPREVIEW_CB_Func;
            struParam.szSafeKey = strVoideKey;
            string strFileName = szDevSerial + "-" + iChannelNo.ToString() + "-";
            m_fileNameMap.Add(m_previewWnd, strFileName);
            int iRet = HPNetSDK.HPNet_StartRealPlay(szDevSerial, iChannelNo, ref struParam, (IntPtr)m_previewWnd);
            if (-1 == iRet)
            {
                strTmp = "HPNet_StartRealPlay failed. Error code = " + HPNetSDK.HPNet_GetLastError().ToString() + "szDevSerial = " + szDevSerial;
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                m_fileNameMap.Remove(m_previewWnd);
                return false;
            }
            strTmp = "HPNet_StartRealPlay start success! Preview handle =" + iRet.ToString();
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            m_iHandle = iRet;
            return true;
        }

        //preview callback;
        public static void fnPreviewCallBack(int iRealPlayHandle, int iType, int iSubType, IntPtr pData, int iLen, IntPtr pUser)
        {
            IntPtr hWnd = pUser;
            if (0 == iType && 1 == iSubType)
            {
                //create file handle
                if (iLen > 0 && m_bsavefile)
                {
                    string strname = "";
                    if (m_fileNameMap.Keys.Contains((int)hWnd))
                    {
                        strname = m_fileNameMap[(int)hWnd];
                    }
                    var time = DateTime.Now.ToLocalTime().ToString();
                    string strTime = string.Format("{0:D4}{1:D2}{2:D2}{3:D2}{4:D2}{5:D2}", DateTime.Now.Year, DateTime.Now.Month, DateTime.Now.Day,
                        DateTime.Now.Hour, DateTime.Now.Minute, DateTime.Now.Second);

                    string strFileName = strname + strTime + ".mp4";
                    if (!Directory.Exists(".\\PriviewFile\\"))
                    {
                        Directory.CreateDirectory(".\\PriviewFile\\");
                    }
                    var file = new FileStream(".\\PriviewFile\\" + strFileName, FileMode.Create);
                    var bw = new BinaryWriter(file);
                    m_fileHandleMap.Add(iRealPlayHandle, bw);
                    byte[] strStreamData = new byte[iLen];
                    Marshal.Copy(pData, strStreamData, 0, iLen);
                    bw.Write(strStreamData, 0, iLen);
                }
                int iPlayPort = -1;
                if (!PlayCtrl.PlayM4_GetPort(ref iPlayPort))
                {
                    return;
                }
                lock (m_handleMap)
                {
                    if (m_handleMap.Keys.Contains(iRealPlayHandle))
                    {
                        m_handleMap.Remove(iRealPlayHandle);
                    }
                    m_handleMap.Add(iRealPlayHandle, iPlayPort);
                }

                if (iLen > 0)
                {
                    if (!PlayCtrl.PlayM4_SetStreamOpenMode(iPlayPort, PlayCtrl.STREAME_REALTIME))
                    {
                        return;
                    }

                    if (!PlayCtrl.PlayM4_OpenStream(iPlayPort, pData, (uint)iLen, 1024 * 1024))
                    {
                        return;
                    }

                    if (!PlayCtrl.PlayM4_Play(iPlayPort, hWnd))
                    {
                        return;
                    }
                }
            }
            else if (0 == iType && 2 == iSubType)
            {
                if (iLen > 0 && m_handleMap.Keys.Contains(iRealPlayHandle) && m_handleMap[iRealPlayHandle] != -1)
                {
                    if (m_fileHandleMap.Keys.Contains(iRealPlayHandle))
                    {
                        byte[] strStreamData = new byte[iLen];
                        Marshal.Copy(pData, strStreamData, 0, iLen);
                        m_fileHandleMap[iRealPlayHandle].Write(strStreamData, 0, iLen);
                    }
                    if (!PlayCtrl.PlayM4_InputData(m_handleMap[iRealPlayHandle], pData, (uint)iLen))
                    {
                        return;
                    }
                }
            }

            else if (1 == iType && 0 == iSubType)
            {
                return;
            }

            else if (1 == iType && 1 == iSubType)
            {
                return;
            }
            else if (1 == iType && 2 == iSubType)
            {
                return;
            }
            else
            {
                return;
            }

            return;
        }
		
		
        //public bool zoomIn(Rectangle originRect, Rectangle targetRect)
        //{
        //    int pWidth = 0;
        //    int pHeight = 0;
        //    string strTmp;
        //    if (!HPNetSDK.HPNet_GetRealPlayPictureSize(m_iHandle, ref pWidth, ref pHeight))
        //    {
        //        if (HPNetSDK.HPNet_GetLastError() != 5)
        //        {
        //            strTmp = "HPNet_GetRealPlayPictureSize failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
        //            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
        //            return false;
        //        }
        //    }

        //    //Ratio Check
        //    double ratioWidth = pWidth / (originRect.Width + 0.0);
        //    double ratioHeight = pHeight / (originRect.Height + 0.0);

        //    int left = (int)(ratioWidth * targetRect.Left);
        //    int top = (int)(ratioHeight * targetRect.Top);
        //    int right = (int)(ratioWidth * targetRect.Right);
        //    int bottom = (int)(ratioHeight * targetRect.Bottom);
      

        //    Console.WriteLine(right + " + " + bottom);

        //    if (left < 0)
        //    {
        //        left = 0;
        //    }
        //    if (top < 0)
        //    {
        //        top = 0;
        //    }
        //    if (right > (int)pWidth)
        //    {
        //        right = (int)pWidth;
        //    }
        //    if (bottom > (int)pHeight)
        //    {
        //        bottom = (int)pHeight;
        //    }


        //    //HPNET_RECT srcRect = new HPNET_RECT();

        //    tagRECT srcRect = new tagRECT();
        //    srcRect.left = left;
        //    srcRect.top = top;
        //    srcRect.right = right;
        //    srcRect.bottom = bottom;

        //    // Call PlayM4_SetDisplayRegion
        //    bool ret = PlayCtrl.PlayM4_SetDisplayRegion(m_iHandle, 0, ref srcRect, IntPtr.Zero, true);

        //    // Call HPNet_RealPlayZoomIn
        //    // IntPtr srcRectPtr = Marshal.AllocHGlobal(Marshal.SizeOf(srcRect));
        //    //Marshal.StructureToPtr(srcRect, srcRectPtr, true);
        //    //bool ret = HPNetSDK.HPNet_RealPlayZoomIn(m_iHandle, 0, IntPtr.Zero, srcRectPtr, true);
        //    //Marshal.FreeHGlobal(srcRectPtr);



        //    if (!ret)
        //    {
        //        strTmp = "HPNet_RealPlayZoomIn failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
        //        HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
        //    }

        //    return ret;
        //}

    //    public bool manualSnap()
    //    {
    //        string strTmp;
    //        if (-1 == m_iHandle)
    //        {
    //            return false;
    //        }
    //        strTmp = "Manual snap preview handle = " + m_iHandle.ToString();
    //        HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
    //        IntPtr response;
    //        int iResponseLen = 0;
    //        if (!HPNetSDK.HPNet_RealPlayManualSnap(m_iHandle, PICTURE_TYPE.HPNet_JPEG, out response, ref iResponseLen))
    //        {
    //            strTmp = "HPNet_RealPlayManualSnap failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
    //            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
    //            return false;
    //        }
			
			 //// Save the pic in D:/
    //        if (response != IntPtr.Zero && iResponseLen > 0)
    //        {
    //            byte[] imageData = new byte[iResponseLen];
    //            Marshal.Copy(response, imageData, 0, iResponseLen);

    //            string fileName = "snapshot_" + DateTime.Now.ToString("yyyyMMddHHmmss") + ".jpg";
    //            string filePath = Path.Combine("D:/", fileName);

    //            try
    //            {
    //                File.WriteAllBytes(filePath, imageData);
    //                strTmp = "Snapshot saved to: " + filePath;
    //                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
    //            }
    //            catch (Exception ex)
    //            {
    //                strTmp = "Error saving snapshot: " + ex.Message;
    //                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
    //                return false;
    //            }
    //        }
    //        else
    //        {
    //            strTmp = "No data received for snapshot.";
    //            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
    //            return false;
    //        }
			
    //        return true;
    //    }

        public bool stopPreview()
        {
            string strTmp;
            if (-1 == m_iHandle)
            {
                return true;
            }
            strTmp = "Stop preview handle = " + m_iHandle.ToString();
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            if (!HPNetSDK.HPNet_StopRealPlay(m_iHandle))
            {
                if(HPNetSDK.HPNet_GetLastError() != 5)
                {
                    strTmp = "HPNet_StopRealPlay failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                    return false;
                }
            }
            if (m_handleMap.Keys.Contains(m_iHandle))
            {
                PlayCtrl.PlayM4_Stop(m_handleMap[m_iHandle]);
                PlayCtrl.PlayM4_CloseStream(m_handleMap[m_iHandle]);
                PlayCtrl.PlayM4_FreePort(m_handleMap[m_iHandle]);
            }
            if(m_bsavefile && m_fileHandleMap.Keys.Contains(m_iHandle))
            {
                m_fileHandleMap[m_iHandle].Close();
            }
            m_iHandle = -1;
            strTmp = "Stop preview success!";
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            return true;
        }

        public bool openPreviewSound()
        {
            string strTmp;
            if (-1 == m_iHandle)
            {
                return true;
            }
            if (m_handleMap.Keys.Contains(m_iHandle))
            {
                if (!PlayCtrl.PlayM4_PlaySound(m_handleMap[m_iHandle]))
                {
                    strTmp = "PlayM4_PlaySound failed! Error code = " + PlayCtrl.PlayM4_GetLastError(m_handleMap[m_iHandle]).ToString() + ", handle = " + m_iHandle.ToString();
                    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                    return false;
                }
            }
            strTmp = "PlayM4_PlaySound successed! Handle = " + m_iHandle.ToString();
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            return true;
        }

        public bool closePreviewSound()
        {
            string strTmp;
            if (-1 == m_iHandle)
            {
                return true;
            }
            if (m_handleMap.Keys.Contains(m_iHandle))
            {
                if (!PlayCtrl.PlayM4_StopSound())
                {
                    strTmp = "PlayM4_StopSound failed! Error code = " + PlayCtrl.PlayM4_GetLastError(m_handleMap[m_iHandle]);
                    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                    return false;
                }
            }
            strTmp = "PlayM4_StopSound successed! Handle = " + m_iHandle.ToString();
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            return true;
        }
    }

    public partial class VoioceTalkInstance
    {
        private static VoiceTalkMsgCallBack fnVOICETALK_CB_Func = new VoiceTalkMsgCallBack(fnVoiceTalkMsgCallBack);
        public int m_iHandle = -1;

        public static void fnVoiceTalkMsgCallBack(int iVoiceTalkHandle, int iSubType, IntPtr pUser)
        {
            string strTmp;
            if (18 == iSubType)
            {
                //INS_VOICETALK_EXCEPTION
                strTmp = "VoiceTalk exception. Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                //HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            }
            return;
        }

        public bool startVoiceTalk(string szDevSerial, int iChannelNo)
        {
            string strTmp;
            HPNet_VOICETALK_PARAM struParam = new HPNet_VOICETALK_PARAM();
            struParam.pCallBack = fnVOICETALK_CB_Func;
            struParam.iChannelNo = iChannelNo;
            int pUser = 0;
            m_iHandle = HPNetSDK.HPNet_StartVoiceTalk(szDevSerial, ref struParam, (IntPtr)pUser);
            if (-1 == m_iHandle)
            {
                strTmp = "HPNet_StartVoiceTalk failed. Error code = " + HPNetSDK.HPNet_GetLastError().ToString() + " szDevSerial = " + szDevSerial;
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return false;
            }
            strTmp = "HPNet_StartVoiceTalk start success! VoiceTalk handle =" + m_iHandle.ToString();
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            return true;
        }

        public bool stopVoiceTalk()
        {
            string strTmp;
            if (-1 == m_iHandle)
            {
                strTmp = "VoiceTalk has stopped";
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return false;
            }
            strTmp = "Stop voicetalk handle = " + m_iHandle.ToString();
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            if (!HPNetSDK.HPNet_StopVoiceTalk(m_iHandle))
            {
                if (HPNetSDK.HPNet_GetLastError() != 5)
                {
                    strTmp = "HPNet_StopVoiceTalk failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                    return false;
                }
            }
            m_iHandle = -1;
            strTmp = "Stop voicetalk success!";
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            return true;
        }
    }
}
