using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Data;
using System.Drawing;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace HPNetSDKDemo
{
    public partial class Login : Form
    {
        private bool m_loginSucc = false;

        public Login()
        {
            InitializeComponent();
        }

        public bool getLoginInfo(ref string ARCID, ref string ARCKey, ref string PlatFormAddr)
        {
            this.ShowDialog();
            if (m_loginSucc)
            {
                ARCID = textARCID.Text;
                ARCKey = textARCKey.Text;
                PlatFormAddr = textPlatFormAddr.Text;

                return true;
            }
            else
            {
                return false;
            }
        }

        private void btnLogin_Click(object sender, EventArgs e)
        {
            m_loginSucc = true;
            this.Close();
        }
    }
}
