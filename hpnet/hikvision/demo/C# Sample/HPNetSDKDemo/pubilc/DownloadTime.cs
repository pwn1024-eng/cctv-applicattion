using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Drawing;
using System.Data;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace HPNetSDKDemo.pubilc
{
    public partial class DownloadTime : UserControl
    {
        public DownloadTime()
        {
            InitializeComponent();
        }

        public void clearDownloadTime()
        {
            textBoxStartTime.Clear();
            textBoxEndTime.Clear();
        }

        public void setDownload(string startTime, string endTime)
        {
            textBoxStartTime.Text = startTime;
            textBoxEndTime.Text = endTime;
        }

        public void getDownloadTime(ref string startTime, ref string endTime)
        {
            startTime = textBoxStartTime.Text;
            endTime = textBoxEndTime.Text;
        }
    }
}
