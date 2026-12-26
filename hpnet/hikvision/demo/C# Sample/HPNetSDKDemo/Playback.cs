using System;
using System.Collections.Generic;
using System.Drawing;
using System.Windows.Forms;
using System.Runtime.InteropServices;
using HPNetSDKDemo.pubilc;
using System.IO;

namespace HPNetSDKDemo
{

    public partial class Playback : UserControl
    {
        public ChannelInput m_channelList = new ChannelInput();
        public SearchVideo m_searchVideo = new SearchVideo();
        private bool m_playbackIsStarted = false;
        private bool m_playbackIsPaused = false;
        private List<PlaybackInstance> m_PlaybackInstanceList = new List<PlaybackInstance>();
        private List<System.Windows.Forms.Panel> m_listPanel = new List<System.Windows.Forms.Panel>();
        private int m_selectPanel = 0;
        private int m_playbackNum = 0;
        private bool m_bopenSound = false;

        private bool bPanel1Max = false;
        private bool bPane12Max = false;
        private bool bPane13Max = false;
        private bool bPane14Max = false;
        private bool blnDraw = false;
        private Point start;//画框的起始点
        private Point end;//画框的结束点<br>bool blnDraw;//判断是否绘制<br>Rectangel rect;
        private Rectangle rect;

        private Color panelBorderColor = Color.Black;
        private int wigth = 0;

        public Playback()
        {
            InitializeComponent();
        }

        private void Playback_Load(object sender, EventArgs e)
        {
            m_searchVideo.Show();
            groupBox_playback_PreConfig.Controls.Clear();
            groupBox_playback_PreConfig.Controls.Add(m_searchVideo);

            scale_cmb.SelectedIndex = 4;
        }

        public void closePlayBackSource()
        {
            if (m_playbackIsStarted)
            {
                for (int i = 0; i < m_PlaybackInstanceList.Count; ++i)
                {
                    if (!m_PlaybackInstanceList[i].stopPlayBack())
                    {
                        return;
                    }
                    m_PlaybackInstanceList[i].m_iHandle = -1;
                }
                panel_review5.Visible = true;
                m_PlaybackInstanceList.Clear();
                m_playbackIsStarted = false;
                m_searchVideo.unlockSearchVideoResource();
                button_start_playback.Text = "Start Playback";

                m_bopenSound = false;
                button_playback_sound.Text = "Audio On";

                m_playbackIsPaused = false;
                button_pause.Text = "Pause";
            }
        }

        static private void sort(List<PlaybackTime> playbackTimeList)
        {
            playbackTimeList.Sort(
                delegate (PlaybackTime st1, PlaybackTime st2)
                {
                    return st1.startTime.CompareTo(st2.startTime);
                }
                );
        }

        private void review5_MouseDown(object sender, MouseEventArgs e)
        {
            start = e.Location;
            Invalidate();
            blnDraw = true;
        }

        private void review5_MouseUp(object sender, MouseEventArgs e)
        {
            blnDraw = false; //结束绘制
            string strTmp = "rect = " + Convert.ToString(rect.Left) + 
                ","+ Convert.ToString(rect.Top) +
                "," + Convert.ToString(rect.Right) +
                "," + Convert.ToString(rect.Bottom);
            Rectangle rect222 = panel_review5.DisplayRectangle;
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);

             strTmp = "rect222 = " + Convert.ToString(rect222.Left) +
                "," + Convert.ToString(rect222.Top) +
                "," + Convert.ToString(rect222.Right) +
                "," + Convert.ToString(rect222.Bottom);
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);

            if(1 == m_PlaybackInstanceList.Count)
            {
                m_PlaybackInstanceList[0].electronicZoom(rect222, rect);
            }

        }

        private void review5_MouseMove(object sender, MouseEventArgs e)
        {
            if (blnDraw)
            {
                if (e.Button != MouseButtons.Left)//判断是否按下左键
                    return;
                Point tempEndPoint = e.Location; //记录框的位置和大小
                rect.Location = new Point(
                Math.Min(start.X, tempEndPoint.X),
                Math.Min(start.Y, tempEndPoint.Y));
                rect.Size = new Size(
                Math.Abs(start.X - tempEndPoint.X),
                Math.Abs(start.Y - tempEndPoint.Y));
                panel_review5.Invalidate();
            }
        }

        private void review5_Paint(object sender, PaintEventArgs e)
        {
            if (blnDraw)
            {
                //if (panel_review5. != null)
                //{
                    if (rect != null && rect.Width > 0 && rect.Height > 0)
                    {
                        e.Graphics.DrawRectangle(new Pen(Color.Red, 3), rect);//重新绘制颜色为红色
                    }
                //}
            }

        }

        private void button_start_playback_Click(object sender, EventArgs e)
        {
            string selectDeviceSerial = m_searchVideo.getDeviceSerial();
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
            if (!m_playbackIsStarted)
            {
                int iChannelNum = -1;
                m_PlaybackInstanceList.Clear();
                m_searchVideo.getDeviceChannelNo(ref iChannelNum);
                List<PlaybackTime> playbackTimeList = null;
                m_searchVideo.getSelectPlaybackTimeList(ref playbackTimeList);
                sort(playbackTimeList);
 
                string strTmp = "";
                m_playbackNum = playbackTimeList.Count;
                if (1 == m_playbackNum)
                {
                    panel_review5.Visible = true;
                }
                else if(1 < m_playbackNum && m_playbackNum <= 4)
                {
                    panel_review5.Visible = false;
                    m_listPanel.Add(playback_panel_review1);
                    m_listPanel.Add(playback_panel_review2);
                    m_listPanel.Add(playback_panel_review3);
                    m_listPanel.Add(playback_panel_review4);
                }
                else
                {
                    strTmp = "Playback path number error!";
                    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                    return;
                }

                //streamConfig.setClientMode();

                for (int i = 0; i < m_playbackNum; ++i)
                {
                    var playbackInstance = new PlaybackInstance();
                    if (1 == m_playbackNum)
                    {
                        playbackInstance.m_playBackWnd = (int)this.panel_review5.Handle;
                    }
                    else
                    {
                        playbackInstance.m_playBackWnd = (int)this.m_listPanel[i].Handle;
                    }
                    if (!playbackInstance.startPlayBack(playbackTimeList[i].startTime, playbackTimeList[i].endTime, textPlayBackVideoKey.Text.ToString(), selectDeviceSerial, iChannelNum))
                    {
                        continue;
                    }
                    else
                    {
                        m_PlaybackInstanceList.Add(playbackInstance);
                    }
                }
                m_playbackIsStarted = true;
                m_searchVideo.lockSearchVideoResource();
                button_start_playback.Text = "Stop Playback";
            }
            else
            {
                for (int i = 0;i < m_PlaybackInstanceList.Count; ++i)
                {
                    if(!m_PlaybackInstanceList[i].stopPlayBack())
                    {
                        return;
                    }
                    m_PlaybackInstanceList[i].m_iHandle = -1;
                }
                panel_review5.Visible = true;
                m_PlaybackInstanceList.Clear();
                m_playbackIsStarted = false;
                m_searchVideo.unlockSearchVideoResource();
                button_start_playback.Text = "Start Playback";

                m_bopenSound = false;
                button_playback_sound.Text = "Audio On";

                m_playbackIsPaused = false;
                button_pause.Text = "Pause";
            }
        }

        private void button_pause_Click(object sender, EventArgs e)
        {
            if (!m_playbackIsStarted)
            {
                m_playbackIsPaused = false;
                button_pause.Text = "Pause";
                return;
            }

            if (1 == m_playbackNum)
            {
                if (!m_playbackIsPaused)
                {
                    if (!m_PlaybackInstanceList[0].pausePlayBack())
                    {
                        return;
                    }
                    m_playbackIsPaused = true;
                    button_pause.Text = "Resume";
                }
                else
                {
                    if (!m_PlaybackInstanceList[0].resumePlayBack())
                    {
                        return;
                    }
                    m_playbackIsPaused = false;
                    button_pause.Text = "Pause";
                }
            }
            else if (1 < m_playbackNum && m_playbackNum <= 4)
            {
                System.Windows.Forms.Panel selectPanel = panel_review5;
                if (0 == m_selectPanel)
                {
                    return;
                }
                else if (1 == m_selectPanel)
                {
                    selectPanel = playback_panel_review1;
                }
                else if (2 == m_selectPanel)
                {
                    selectPanel = playback_panel_review2;
                }
                else if (3 == m_selectPanel)
                {
                    selectPanel = playback_panel_review3;
                }
                else if (4 == m_selectPanel)
                {
                    selectPanel = playback_panel_review4;
                }
                else if (5 == m_selectPanel)
                {
                    selectPanel = panel_review5;
                }
                else
                {
                    return;
                }
                for (int i = 0; i < m_PlaybackInstanceList.Count; ++i)
                {
                    if (m_PlaybackInstanceList[i].m_playBackWnd == (int)selectPanel.Handle)
                    {
                        if(!m_PlaybackInstanceList[i].m_bPaused)
                        {
                            if (!m_PlaybackInstanceList[i].pausePlayBack())
                            {
                                return;
                            }
                            m_PlaybackInstanceList[i].m_bPaused = true;
                            button_pause.Text = "Resume";
                        }
                        else
                        {
                            if (!m_PlaybackInstanceList[i].resumePlayBack())
                            {
                                return;
                            }
                            m_PlaybackInstanceList[i].m_bPaused = false;
                            button_pause.Text = "Pause";
                        }
                    }
                }
            }
        }



        private void set_scale_button_Click(object sender, EventArgs e)
        {
            string strScale = scale_cmb.Text;
            int iScale = -1;
            if("1X" == strScale)
            {
                iScale = 1;
            }
            else if ("2X" == strScale)
            {
                iScale = 2;
            }
            else if ("1/2X" == strScale)
            {
                iScale = 3;
            }
            else if ("4X" == strScale)
            {
                iScale = 4;
            }
            else if ("1/4X" == strScale)
            {
                iScale = 5;
            }
            else if ("8X" == strScale)
            {
                iScale = 6;
            }
            else if ("1/8X" == strScale)
            {
                iScale = 7;
            }
            else if ("16X" == strScale)
            {
                iScale = 8;
            }
            else if ("1/16X" == strScale)
            {
                iScale = 9;
            }
            else
            {
                string strTmp = "Scale error!";
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            }

            if (!m_playbackIsStarted)
            {
                return;
            }

            if (1 == m_playbackNum)
            {
                m_PlaybackInstanceList[0].scalePlayBack(iScale);
            }
            else if (1 < m_playbackNum && m_playbackNum <= 4)
            {
                System.Windows.Forms.Panel selectPanel = panel_review5;
                if (0 == m_selectPanel)
                {
                    return;
                }
                else if (1 == m_selectPanel)
                {
                    selectPanel = playback_panel_review1;
                }
                else if (2 == m_selectPanel)
                {
                    selectPanel = playback_panel_review2;
                }
                else if (3 == m_selectPanel)
                {
                    selectPanel = playback_panel_review3;
                }
                else if (4 == m_selectPanel)
                {
                    selectPanel = playback_panel_review4;
                }
                else if (5 == m_selectPanel)
                {
                    selectPanel = panel_review5;
                }
                else
                {
                    return;
                }
                for (int i = 0; i < m_PlaybackInstanceList.Count; ++i)
                {
                    if (m_PlaybackInstanceList[i].m_playBackWnd == (int)selectPanel.Handle)
                    {
                        m_PlaybackInstanceList[i].scalePlayBack(iScale);
                    }
                }
            }

        }

        private void panel_review5_Click(object sender, EventArgs e)
        {
            m_selectPanel = 5;
            playback_panel_review1.BorderStyle = System.Windows.Forms.BorderStyle.None;
            playback_panel_review2.BorderStyle = System.Windows.Forms.BorderStyle.None;
            playback_panel_review3.BorderStyle = System.Windows.Forms.BorderStyle.None;
            playback_panel_review4.BorderStyle = System.Windows.Forms.BorderStyle.None;
            panel_review5.BorderStyle = System.Windows.Forms.BorderStyle.Fixed3D;
        }

        private void playback_panel_review1_Click(object sender, EventArgs e)
        {
            m_selectPanel = 1;
            for(int i = 0; i < m_PlaybackInstanceList.Count;++i)
            {
                if(m_PlaybackInstanceList[i].m_playBackWnd == (int)this.playback_panel_review1.Handle)
                {
                    if(m_PlaybackInstanceList[i].m_bPaused)
                    {
                        button_pause.Text = "Resume";
                    }
                    else
                    {
                        button_pause.Text = "Pause";
                    }
                    if(!m_PlaybackInstanceList[i].m_bOpenSound)
                    {
                        button_playback_sound.Text = "Audio On";
                    }
                    else
                    {
                        button_playback_sound.Text = "Audio Off";
                    }
                }
            }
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

        private void playback_panel_review1_DoubleClick(object sender, EventArgs e)
        {
            if (!bPanel1Max)
            {
                panel_review5.Visible = false;
                playback_panel_review2.Visible = false;
                playback_panel_review3.Visible = false;
                playback_panel_review4.Visible = false;
                playback_panel_review1.Location = new Point(0, 0);
                playback_panel_review1.Size = new Size(339, 263);
                playback_panel_review1.Visible = true;
                bPanel1Max = true;
                panel1.Visible = true;
                panel1.Location = new Point(3, 3);
                panel1.Size = new Size(339, 263);
                panel2.Visible = false;
                panel3.Visible = false;
                panel4.Visible = false;
            }
            else
            {
                panel_review5.Visible = false;
                playback_panel_review2.Visible = true;
                playback_panel_review3.Visible = true;
                playback_panel_review4.Visible = true;
                playback_panel_review1.Location = new Point(2, 2);
                playback_panel_review1.Size = new Size(167, 126);
                playback_panel_review1.Visible = true;
                bPanel1Max = false;
                panel1.Visible = true;
                panel1.Location = new Point(2, 10);
                panel1.Size = new Size(173, 132);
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

        private void playback_panel_review2_Click(object sender, EventArgs e)
        {
            m_selectPanel = 2;
            for (int i = 0; i < m_PlaybackInstanceList.Count; ++i)
            {
                if (m_PlaybackInstanceList[i].m_playBackWnd == (int)this.playback_panel_review2.Handle)
                {
                    if (m_PlaybackInstanceList[i].m_bPaused)
                    {
                        button_pause.Text = "Resume";
                    }
                    else
                    {
                        button_pause.Text = "Pause";
                    }
                    if (!m_PlaybackInstanceList[i].m_bOpenSound)
                    {
                        button_playback_sound.Text = "Audio On";
                    }
                    else
                    {
                        button_playback_sound.Text = "Audio Off";
                    }
                }
            }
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

        private void playback_panel_review2_DoubleClick(object sender, EventArgs e)
        {
            if (!bPane12Max)
            {
                panel_review5.Visible = false;
                playback_panel_review1.Visible = false;
                playback_panel_review3.Visible = false;
                playback_panel_review4.Visible = false;
                playback_panel_review2.Location = new Point(0, 0);
                playback_panel_review2.Size = new Size(339, 263);
                playback_panel_review2.Visible = true;
                bPane12Max = true;
                panel1.Visible = false;
                panel2.Visible = true;
                panel2.Location = new Point(3, 3);
                panel2.Size = new Size(339, 263);
                panel3.Visible = false;
                panel4.Visible = false;
            }
            else
            {
                panel_review5.Visible = false;
                playback_panel_review1.Visible = true;
                playback_panel_review3.Visible = true;
                playback_panel_review4.Visible = true;
                playback_panel_review2.Location = new Point(2, 2);
                playback_panel_review2.Size = new Size(165, 126);
                playback_panel_review2.Visible = true;
                bPane12Max = false;
                panel1.Visible = true;
                panel2.Visible = true;
                panel2.Location = new Point(175, 10);
                panel2.Size = new Size(171, 132);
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

        private void playback_panel_review3_Click(object sender, EventArgs e)
        {
            m_selectPanel = 3;
            for (int i = 0; i < m_PlaybackInstanceList.Count; ++i)
            {
                if (m_PlaybackInstanceList[i].m_playBackWnd == (int)this.playback_panel_review3.Handle)
                {
                    if (m_PlaybackInstanceList[i].m_bPaused)
                    {
                        button_pause.Text = "Resume";
                    }
                    else
                    {
                        button_pause.Text = "Pause";
                    }
                    if (!m_PlaybackInstanceList[i].m_bOpenSound)
                    {
                        button_playback_sound.Text = "Audio On";
                    }
                    else
                    {
                        button_playback_sound.Text = "Audio Off";
                    }
                }
            }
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

        private void playback_panel_review3_DoubleClick(object sender, EventArgs e)
        {
            if (!bPane13Max)
            {
                panel_review5.Visible = false;
                playback_panel_review1.Visible = false;
                playback_panel_review2.Visible = false;
                playback_panel_review4.Visible = false;
                playback_panel_review3.Location = new Point(0, 0);
                playback_panel_review3.Size = new Size(339, 263);
                playback_panel_review3.Visible = true;
                bPane13Max = true;
                panel1.Visible = false;
                panel2.Visible = false;
                panel3.Visible = true;
                panel3.Location = new Point(3, 4);
                panel3.Size = new Size(339, 263);
                panel4.Visible = false;
            }
            else
            {
                panel_review5.Visible = false;
                playback_panel_review1.Visible = true;
                playback_panel_review2.Visible = true;
                playback_panel_review4.Visible = true;
                playback_panel_review3.Location = new Point(2, 2);
                playback_panel_review3.Size = new Size(167, 126);
                playback_panel_review3.Visible = true;
                bPane13Max = false;
                panel1.Visible = true;
                panel2.Visible = true;
                panel3.Visible = true;
                panel3.Location = new Point(2, 142);
                panel3.Size = new Size(173, 132);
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

        private void playback_panel_review4_Click(object sender, EventArgs e)
        {
            m_selectPanel = 4;
            for (int i = 0; i < m_PlaybackInstanceList.Count; ++i)
            {
                if (m_PlaybackInstanceList[i].m_playBackWnd == (int)this.playback_panel_review4.Handle)
                {
                    if (m_PlaybackInstanceList[i].m_bPaused)
                    {
                        button_pause.Text = "Resume";
                    }
                    else
                    {
                        button_pause.Text = "Pause";
                    }
                    if (!m_PlaybackInstanceList[i].m_bOpenSound)
                    {
                        button_playback_sound.Text = "Audio On";
                    }
                    else
                    {
                        button_playback_sound.Text = "Audio Off";
                    }
                }
            }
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

        private void playback_panel_review4_DoubleClick(object sender, EventArgs e)
        {
            if (!bPane14Max)
            {
                panel_review5.Visible = false;
                playback_panel_review1.Visible = false;
                playback_panel_review2.Visible = false;
                playback_panel_review3.Visible = false;
                playback_panel_review4.Location = new Point(0, 0);
                playback_panel_review4.Size = new Size(339, 263);
                playback_panel_review4.Visible = true;
                bPane14Max = true;
                panel1.Visible = false;
                panel2.Visible = false;
                panel3.Visible = false;
                panel4.Visible = true;
                panel4.Location = new Point(3, 4);
                panel4.Size = new Size(339, 263);
            }
            else
            {
                panel_review5.Visible = false;
                playback_panel_review1.Visible = true;
                playback_panel_review2.Visible = true;
                playback_panel_review3.Visible = true;
                playback_panel_review4.Location = new Point(2, 2);
                playback_panel_review4.Size = new Size(165, 126);
                playback_panel_review4.Visible = true;
                bPane14Max = false;
                panel1.Visible = true;
                panel2.Visible = true;
                panel3.Visible = true;
                panel4.Visible = true;
                panel4.Location = new Point(175, 142);
                panel4.Size = new Size(171, 132);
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

        private void button_playback_sound_Click(object sender, EventArgs e)
        {

            if (!m_playbackIsStarted)
            {
                m_bopenSound = false;
                button_playback_sound.Text = "Audio On";
                return;
            }
            if (1 == m_playbackNum)
            {
                if (!m_bopenSound)
                {
                    if (!m_PlaybackInstanceList[0].openPlayBackSound())
                    {
                        return;
                    }
                    m_bopenSound = true;
                    button_playback_sound.Text = "Audio Off";
                }
                else
                {
                    if (!m_PlaybackInstanceList[0].closePlayBackSound())
                    {
                        return;
                    }
                    m_bopenSound = false;
                    button_playback_sound.Text = "Audio On";
                }
            }
            else if (1 < m_playbackNum && m_playbackNum <= 4)
            {
                System.Windows.Forms.Panel selectPanel = panel_review5;
                if (0 == m_selectPanel)
                {
                    return;
                }
                else if (1 == m_selectPanel)
                {
                    selectPanel = playback_panel_review1;
                }
                else if (2 == m_selectPanel)
                {
                    selectPanel = playback_panel_review2;
                }
                else if (3 == m_selectPanel)
                {
                    selectPanel = playback_panel_review3;
                }
                else if (4 == m_selectPanel)
                {
                    selectPanel = playback_panel_review4;
                }
                else if (5 == m_selectPanel)
                {
                    selectPanel = panel_review5;
                }
                else
                {
                    return;
                }
                for (int i = 0; i < m_PlaybackInstanceList.Count; ++i)
                {
                    if (m_PlaybackInstanceList[i].m_playBackWnd == (int)selectPanel.Handle)
                    {
                        if (!m_PlaybackInstanceList[i].m_bOpenSound)
                        {
                            if (!m_PlaybackInstanceList[i].openPlayBackSound())
                            {
                                return;
                            }
                            for(int j = 0;j < m_PlaybackInstanceList.Count; j++)
                            {
                                m_PlaybackInstanceList[j].m_bOpenSound = false;
                            }
                            m_PlaybackInstanceList[i].m_bOpenSound = true;
                            button_playback_sound.Text = "Audio Off";
                        }
                        else
                        {
                            if (!m_PlaybackInstanceList[i].closePlayBackSound())
                            {
                                return;
                            }
                            m_PlaybackInstanceList[i].m_bOpenSound = false;
                            button_playback_sound.Text = "Audio On";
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

        private void button1_Click(object sender, EventArgs e)
        {
            if (!m_playbackIsStarted)
            {
                return;
            }
            if (1 == m_playbackNum)
            {
                if (!m_PlaybackInstanceList[0].manualSnap())
                {
                    return;
                }
            }
            else if (1 < m_playbackNum && m_playbackNum <= 4)
            {
                System.Windows.Forms.Panel selectPanel = panel_review5;
                if (0 == m_selectPanel)
                {
                    return;
                }
                else if (1 == m_selectPanel)
                {
                    selectPanel = playback_panel_review1;
                }
                else if (2 == m_selectPanel)
                {
                    selectPanel = playback_panel_review2;
                }
                else if (3 == m_selectPanel)
                {
                    selectPanel = playback_panel_review3;
                }
                else if (4 == m_selectPanel)
                {
                    selectPanel = playback_panel_review4;
                }
                else if (5 == m_selectPanel)
                {
                    selectPanel = panel_review5;
                }
                else
                {
                    return;
                }
                for (int i = 0; i < m_PlaybackInstanceList.Count; ++i)
                {
                    if (m_PlaybackInstanceList[i].m_playBackWnd == (int)selectPanel.Handle)
                    {
                        if (!m_PlaybackInstanceList[i].manualSnap())
                        {
                            return;
                        }
                    }
                }
            }
        }
    }

    public partial class PlaybackInstance
    {
        public int m_playBackWnd = -1;
        public int m_iHandle = -1;
        public bool m_bPaused = false;
        public bool m_bOpenSound = false;


        public bool electronicZoom(Rectangle originRect, Rectangle targetRect)
        {
            //先获取原始大小
            int pWidth = 0;
            int pHeight = 0;
            string strTmp;
            if (!HPNetSDK.HPNet_GetPlayBackPictureSize(m_iHandle, ref pWidth, ref pHeight))
            {
                if (HPNetSDK.HPNet_GetLastError() != 5)
                {
                    strTmp = "HPNet_GetPlayBackPictureSize failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                    return false;
                }
            }

            double ratioWidth = pWidth / (originRect.Width + 0.0);
            double ratioHeight = pHeight / (originRect.Height + 0.0);

            int left = (int)(ratioWidth * targetRect.Left);
            int top = (int)(ratioHeight * targetRect.Top);
            int right = (int)(ratioWidth * targetRect.Right);
            int bottom = (int)(ratioHeight * targetRect.Bottom);
            if (left < 0)
            {
                left = 0;
            }

            if (top < 0)
            {
                top = 0;
            }
            if (right > (int)pWidth)
            {
                right = (int)pWidth;
            }
            if (bottom > (int)pHeight)
            {
                bottom = (int)pHeight;
            }

            HPNET_RECT rectin = new HPNET_RECT();
            rectin.left = left;
            rectin.top = top;
            rectin.right = right;
            rectin.bottom = bottom;
            IntPtr rectinPtr = Marshal.AllocHGlobal(Marshal.SizeOf(rectin));
            Marshal.StructureToPtr(rectin, rectinPtr, true);
            IntPtr i = IntPtr.Zero;
            strTmp = "rectin = " + Convert.ToString(rectin.left) +
            "," + Convert.ToString(rectin.top) +
            "," + Convert.ToString(rectin.right) +
            "," + Convert.ToString(rectin.bottom);
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            bool ret = HPNetSDK.HPNet_PlayBackZoomIn(m_iHandle, 0, i, rectinPtr, true);
            rectin = (HPNET_RECT)Marshal.PtrToStructure(rectinPtr, typeof(HPNET_RECT));
            Marshal.FreeHGlobal(rectinPtr);
            return ret;
        }

        public bool startPlayBack(string startTime, string endTime, string strVoideKey, string szDevSerial, int iChannelNo)
        {
            string strTmp = "";
            HPNet_PLAYBACK_PARAM struParam = new HPNet_PLAYBACK_PARAM();
            struParam.hPlayWnd = (IntPtr)m_playBackWnd;
            struParam.iChannelNo = iChannelNo;
            struParam.pDataCallBack = null;
            struParam.szSafeKey = strVoideKey;
            struParam.szStartTime = startTime;
            struParam.szStopTime = endTime;

            int iRet = HPNetSDK.HPNet_StartPlayBack(szDevSerial, ref struParam, (IntPtr)m_playBackWnd);
            if (-1 == iRet)
            {
                strTmp = "HPNet_StartPlayBack failed. error code = " + HPNetSDK.HPNet_GetLastError().ToString() + "Time=" + struParam.szStartTime
                    + struParam.szStopTime  + "device=" + szDevSerial + "struParam.iChannelNo = " + struParam.iChannelNo + "Wnd = " + struParam.hPlayWnd;
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return false;
            }
            strTmp = "HPNet_StartPlayBack start success! Handle = " + iRet.ToString();
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            m_iHandle = iRet;
            return true;
        }

        public bool stopPlayBack()
        {
            string strTmp = "";
            if (-1 == m_iHandle)
            {
                return true;
            }

            if (!HPNetSDK.HPNet_StopPlayBack(m_iHandle))
            {
                if (HPNetSDK.HPNet_GetLastError() != 5)
                {
                    strTmp = "HPNet_StopPlayBack failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                    HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                    return false;
                }
            }

            strTmp = "Stop playback success! Handle = " + m_iHandle.ToString();
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            m_iHandle = -1;
            return true;
        }

        public bool pausePlayBack()
        {
            string strTmp = "";
            if (-1 == m_iHandle)
            {
                return false;
            }

            if (!HPNetSDK.HPNet_PlayBackPause(m_iHandle))
            {
                strTmp = "HPNet_PlayBackPause failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return false;
            }
            strTmp = "HPNet_PlayBackPause success!";
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            return true;
        }

        public bool manualSnap()
        {
            string strTmp;
            if (-1 == m_iHandle)
            {
                return true;
            }
            //获取一下时间
            HPNET_PLAY_SYSTEM_TIME struTime = new HPNET_PLAY_SYSTEM_TIME();
            if (!HPNetSDK.HPNet_GetPlayCtrlSystemTime(m_iHandle, ref struTime))
            {
                strTmp = "HPNet_GetPlayCtrlSystemTime failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return false;
            }

            strTmp = "manualSnap playback handle = " + m_iHandle.ToString();
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            IntPtr response;
            int iResponseLen = 0;
            if (!HPNetSDK.HPNet_PlayBackManualSnap(m_iHandle, PICTURE_TYPE.HPNet_JPEG, out response, ref iResponseLen))
            {
                strTmp = "HPNet_RealPlayManualSnap failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                HPNetSDK.HPNet_FreeBuf(response);
                return false;
            }
            var time = DateTime.Now.ToLocalTime().ToString();
            string strTime = string.Format("{0:D4}{1:D2}{2:D2}{3:D2}{4:D2}{5:D2}", DateTime.Now.Year, DateTime.Now.Month, DateTime.Now.Day,
                DateTime.Now.Hour, DateTime.Now.Minute, DateTime.Now.Second);
            string strname = "";
            string strFileName = strname + strTime + ".jpg";
            if (!Directory.Exists(".\\Picture\\"))
            {
                Directory.CreateDirectory(".\\Picture\\");
            }
            var file = new FileStream(".\\Picture\\" + strFileName, FileMode.Create);
            var bw = new BinaryWriter(file);
            byte[] strStreamData = new byte[iResponseLen];
            Marshal.Copy(response, strStreamData, 0, iResponseLen);
            bw.Write(strStreamData, 0, iResponseLen);

            HPNetSDK.HPNet_FreeBuf(response);
            return true;
        }

        public bool resumePlayBack()
        {
            string strTmp = "";
            if (-1 == m_iHandle)
            {
                return false;
            }

            if (!HPNetSDK.HPNet_PlayBackResume(m_iHandle))
            {
                strTmp = "HPNet_PlayBackResume failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return false;
            }

            strTmp = "HPNet_PlayBackResume success!";
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            return true;
        }

        public bool scalePlayBack(int iScale)
        {
            string strTmp = "";
            if (-1 == m_iHandle)
            {
                return false;
            }

            if (!HPNetSDK.HPNet_SetPlayBackScale(m_iHandle, iScale))
            {
                strTmp = "HPNet_SetPlayBackScale failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return false;
            }
            strTmp = "HPNet_SetPlayBackScale success!";
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            return true;
        }

        public bool openPlayBackSound()
        {
            string strTmp;
            if (-1 == m_iHandle)
            {
                return true;
            }

            if (!HPNetSDK.HPNet_OpenPlayBackSound(m_iHandle))
            {
                strTmp = "HPNet_OpenPlayBackSound failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString() + ", handle = " + m_iHandle.ToString();
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
                return false;
            }
            strTmp = "HPNet_OpenPlayBackSound successed! Handle = " + m_iHandle.ToString();
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            return true;
        }

        public bool closePlayBackSound()
        {
            string strTmp;
            if (-1 == m_iHandle)
            {
                return true;
            }

            if (!HPNetSDK.HPNet_ClosePlayBackSound(m_iHandle))
            {
                strTmp = "HPNet_ClosePlayBackSound failed! Error code = " + HPNetSDK.HPNet_GetLastError().ToString();
                HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            }
            strTmp = "HPNet_ClosePlayBackSound successed! Handle = " + m_iHandle.ToString();
            HPNetSDKDemo.sdkdemo.printLogInfo(strTmp);
            return true;
        }
    }

}
