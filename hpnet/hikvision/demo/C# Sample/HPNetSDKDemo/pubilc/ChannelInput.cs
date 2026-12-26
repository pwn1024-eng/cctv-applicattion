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
    public partial class ChannelInput : UserControl
    {
        private List<int> m_SelectChannelList = new List<int>();

        public ChannelInput()
        {
            InitializeComponent();
        }

        public void GetChannelNo(ref List<int> channlList)
        {
            m_SelectChannelList.Clear();
            if ("" == beginChannelNo.Text)
            {
                return;
            }

            int beginNo = int.Parse(beginChannelNo.Text);
            m_SelectChannelList.Add(beginNo);

            if ("" != endChannelNo.Text)
            {
                int endNo = int.Parse(endChannelNo.Text);
                while (endNo > beginNo)
                {
                    m_SelectChannelList.Add(endNo);
                    --endNo;
                }
            }

            channlList = m_SelectChannelList;
        }
    }
}
