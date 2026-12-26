namespace HPNetSDKDemo
{
    partial class Download
    {
        /// <summary> 
        /// Required designer variable.
        /// </summary>
        private System.ComponentModel.IContainer components = null;

        /// <summary> 
        /// Clean up any resources being used.
        /// </summary>
        /// <param name="disposing">true if managed resources should be disposed; otherwise, false.</param>
        protected override void Dispose(bool disposing)
        {
            if (disposing && (components != null))
            {
                components.Dispose();
            }
            base.Dispose(disposing);
        }

        #region Component Designer generated code

        /// <summary> 
        /// Required method for Designer support - do not modify 
        /// the contents of this method with the code editor.
        /// </summary>
        private void InitializeComponent()
        {
            this.groupBox_searchVideo = new System.Windows.Forms.GroupBox();
            this.label1 = new System.Windows.Forms.Label();
            this.textSavePath = new System.Windows.Forms.TextBox();
            this.btnBrowse = new System.Windows.Forms.Button();
            this.btnDownLoadStart = new System.Windows.Forms.Button();
            this.groupBox1 = new System.Windows.Forms.GroupBox();
            this.groupBox_downloadTime = new System.Windows.Forms.GroupBox();
            this.btnDownLoadStop = new System.Windows.Forms.Button();
            this.textVideoKey = new System.Windows.Forms.TextBox();
            this.label2 = new System.Windows.Forms.Label();
            this.groupBox1.SuspendLayout();
            this.SuspendLayout();
            // 
            // groupBox_searchVideo
            // 
            this.groupBox_searchVideo.Location = new System.Drawing.Point(4, 3);
            this.groupBox_searchVideo.Name = "groupBox_searchVideo";
            this.groupBox_searchVideo.Size = new System.Drawing.Size(538, 282);
            this.groupBox_searchVideo.TabIndex = 9;
            this.groupBox_searchVideo.TabStop = false;
            // 
            // label1
            // 
            this.label1.AutoSize = true;
            this.label1.Location = new System.Drawing.Point(7, 179);
            this.label1.Name = "label1";
            this.label1.Size = new System.Drawing.Size(77, 12);
            this.label1.TabIndex = 26;
            this.label1.Text = "Saving Path:";
            // 
            // textSavePath
            // 
            this.textSavePath.Anchor = System.Windows.Forms.AnchorStyles.Left;
            this.textSavePath.Location = new System.Drawing.Point(86, 175);
            this.textSavePath.Name = "textSavePath";
            this.textSavePath.Size = new System.Drawing.Size(371, 21);
            this.textSavePath.TabIndex = 27;
            this.textSavePath.Text = "E:\\";
            // 
            // btnBrowse
            // 
            this.btnBrowse.Location = new System.Drawing.Point(456, 173);
            this.btnBrowse.Name = "btnBrowse";
            this.btnBrowse.Size = new System.Drawing.Size(54, 23);
            this.btnBrowse.TabIndex = 28;
            this.btnBrowse.Text = "Browse";
            this.btnBrowse.UseVisualStyleBackColor = true;
            this.btnBrowse.Click += new System.EventHandler(this.btnBrowse_Click);
            // 
            // btnDownLoadStart
            // 
            this.btnDownLoadStart.Location = new System.Drawing.Point(103, 237);
            this.btnDownLoadStart.Name = "btnDownLoadStart";
            this.btnDownLoadStart.Size = new System.Drawing.Size(131, 23);
            this.btnDownLoadStart.TabIndex = 29;
            this.btnDownLoadStart.Text = "Start Downloading";
            this.btnDownLoadStart.UseVisualStyleBackColor = true;
            this.btnDownLoadStart.Click += new System.EventHandler(this.btnDownLoadStart_Click);
            // 
            // groupBox1
            // 
            this.groupBox1.Controls.Add(this.groupBox_downloadTime);
            this.groupBox1.Controls.Add(this.btnDownLoadStop);
            this.groupBox1.Controls.Add(this.textVideoKey);
            this.groupBox1.Controls.Add(this.label2);
            this.groupBox1.Controls.Add(this.btnDownLoadStart);
            this.groupBox1.Controls.Add(this.label1);
            this.groupBox1.Controls.Add(this.btnBrowse);
            this.groupBox1.Controls.Add(this.textSavePath);
            this.groupBox1.Location = new System.Drawing.Point(542, 3);
            this.groupBox1.Name = "groupBox1";
            this.groupBox1.Size = new System.Drawing.Size(515, 282);
            this.groupBox1.TabIndex = 30;
            this.groupBox1.TabStop = false;
            // 
            // groupBox_downloadTime
            // 
            this.groupBox_downloadTime.Location = new System.Drawing.Point(6, 0);
            this.groupBox_downloadTime.Name = "groupBox_downloadTime";
            this.groupBox_downloadTime.Size = new System.Drawing.Size(508, 79);
            this.groupBox_downloadTime.TabIndex = 33;
            this.groupBox_downloadTime.TabStop = false;
            // 
            // btnDownLoadStop
            // 
            this.btnDownLoadStop.Location = new System.Drawing.Point(273, 237);
            this.btnDownLoadStop.Name = "btnDownLoadStop";
            this.btnDownLoadStop.Size = new System.Drawing.Size(131, 23);
            this.btnDownLoadStop.TabIndex = 32;
            this.btnDownLoadStop.Text = "Stop Downloading";
            this.btnDownLoadStop.UseVisualStyleBackColor = true;
            this.btnDownLoadStop.Click += new System.EventHandler(this.btnDownLoadStop_Click);
            // 
            // textVideoKey
            // 
            this.textVideoKey.Location = new System.Drawing.Point(103, 118);
            this.textVideoKey.Name = "textVideoKey";
            this.textVideoKey.Size = new System.Drawing.Size(61, 21);
            this.textVideoKey.TabIndex = 31;
            this.textVideoKey.UseSystemPasswordChar = true;
            // 
            // label2
            // 
            this.label2.AutoSize = true;
            this.label2.Font = new System.Drawing.Font("SimSun", 9F, System.Drawing.FontStyle.Regular, System.Drawing.GraphicsUnit.Point, ((byte)(134)));
            this.label2.Location = new System.Drawing.Point(7, 122);
            this.label2.Name = "label2";
            this.label2.Size = new System.Drawing.Size(95, 12);
            this.label2.TabIndex = 30;
            this.label2.Text = "Encryption Key:";
            // 
            // Download
            // 
            this.AutoScaleDimensions = new System.Drawing.SizeF(6F, 12F);
            this.AutoScaleMode = System.Windows.Forms.AutoScaleMode.Font;
            this.BackColor = System.Drawing.SystemColors.ControlLightLight;
            this.Controls.Add(this.groupBox1);
            this.Controls.Add(this.groupBox_searchVideo);
            this.ForeColor = System.Drawing.SystemColors.ActiveCaptionText;
            this.Name = "Download";
            this.Size = new System.Drawing.Size(1060, 297);
            this.Load += new System.EventHandler(this.Download_Load);
            this.groupBox1.ResumeLayout(false);
            this.groupBox1.PerformLayout();
            this.ResumeLayout(false);

        }

        #endregion
        private System.Windows.Forms.GroupBox groupBox_searchVideo;
        private System.Windows.Forms.Label label1;
        private System.Windows.Forms.TextBox textSavePath;
        private System.Windows.Forms.Button btnBrowse;
        private System.Windows.Forms.Button btnDownLoadStart;
        private System.Windows.Forms.GroupBox groupBox1;
        private System.Windows.Forms.TextBox textVideoKey;
        private System.Windows.Forms.Label label2;
        private System.Windows.Forms.Button btnDownLoadStop;
        private System.Windows.Forms.GroupBox groupBox_downloadTime;
    }
}
