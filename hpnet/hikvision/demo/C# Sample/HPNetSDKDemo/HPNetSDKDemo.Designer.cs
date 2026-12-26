namespace HPNetSDKDemo
{
    partial class HPNetSDKDemo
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
            m_isExit = true;
            if (m_isInit)
            {
                if (!HPNetSDK.HPNet_Fini())
                {
                    printLogInfo("HPNet_Fini failed.");
                }
            }

            if (disposing && (components != null))
            {
                components.Dispose();
            }
            base.Dispose(disposing);
        }

        #region Windows Form Designer generated code

        /// <summary>
        /// Required method for Designer support - do not modify
        /// the contents of this method with the code editor.
        /// </summary>
        private void InitializeComponent()
        {
            this.groupBox1 = new System.Windows.Forms.GroupBox();
            this.download_button = new System.Windows.Forms.Button();
            this.playback_button = new System.Windows.Forms.Button();
            this.preview_button = new System.Windows.Forms.Button();
            this.button_talk_stream = new System.Windows.Forms.Button();
            this.local_config_button = new System.Windows.Forms.Button();
            this.groupBox2 = new System.Windows.Forms.GroupBox();
            this.listViewLogInfo = new System.Windows.Forms.ListView();
            this.columnHeader1 = ((System.Windows.Forms.ColumnHeader)(new System.Windows.Forms.ColumnHeader()));
            this.log_time = ((System.Windows.Forms.ColumnHeader)(new System.Windows.Forms.ColumnHeader()));
            this.log_info = ((System.Windows.Forms.ColumnHeader)(new System.Windows.Forms.ColumnHeader()));
            this.groupBox1.SuspendLayout();
            this.SuspendLayout();
            // 
            // groupBox1
            // 
            this.groupBox1.Controls.Add(this.download_button);
            this.groupBox1.Controls.Add(this.playback_button);
            this.groupBox1.Controls.Add(this.preview_button);
            this.groupBox1.Controls.Add(this.button_talk_stream);
            this.groupBox1.Controls.Add(this.local_config_button);
            this.groupBox1.Location = new System.Drawing.Point(1068, 2);
            this.groupBox1.Name = "groupBox1";
            this.groupBox1.Size = new System.Drawing.Size(175, 630);
            this.groupBox1.TabIndex = 0;
            this.groupBox1.TabStop = false;
            // 
            // download_button
            // 
            this.download_button.Location = new System.Drawing.Point(20, 180);
            this.download_button.Name = "download_button";
            this.download_button.Size = new System.Drawing.Size(137, 34);
            this.download_button.TabIndex = 3;
            this.download_button.TabStop = false;
            this.download_button.Text = "Download";
            this.download_button.UseVisualStyleBackColor = true;
            this.download_button.Click += new System.EventHandler(this.download_button_Click);
            // 
            // playback_button
            // 
            this.playback_button.Location = new System.Drawing.Point(20, 111);
            this.playback_button.Name = "playback_button";
            this.playback_button.Size = new System.Drawing.Size(137, 34);
            this.playback_button.TabIndex = 2;
            this.playback_button.TabStop = false;
            this.playback_button.Text = "Playback";
            this.playback_button.UseVisualStyleBackColor = true;
            this.playback_button.Click += new System.EventHandler(this.playback_button_Click);
            // 
            // preview_button
            // 
            this.preview_button.Location = new System.Drawing.Point(19, 45);
            this.preview_button.Name = "preview_button";
            this.preview_button.Size = new System.Drawing.Size(137, 33);
            this.preview_button.TabIndex = 1;
            this.preview_button.TabStop = false;
            this.preview_button.Text = "Live View";
            this.preview_button.UseMnemonic = false;
            this.preview_button.UseVisualStyleBackColor = true;
            this.preview_button.Click += new System.EventHandler(this.preview_button_Click);
            // 
            // button_talk_stream
            // 
            this.button_talk_stream.Location = new System.Drawing.Point(20, 245);
            this.button_talk_stream.Name = "button_talk_stream";
            this.button_talk_stream.Size = new System.Drawing.Size(136, 35);
            this.button_talk_stream.TabIndex = 0;
            this.button_talk_stream.TabStop = false;
            this.button_talk_stream.Text = "VoiceTalk Stream Transport";
            this.button_talk_stream.UseVisualStyleBackColor = true;
            this.button_talk_stream.Click += new System.EventHandler(this.voicetalk_stream_button_Click);
            // 
            // local_config_button
            // 
            this.local_config_button.Location = new System.Drawing.Point(20, 310);
            this.local_config_button.Name = "local_config_button";
            this.local_config_button.Size = new System.Drawing.Size(137, 32);
            this.local_config_button.TabIndex = 0;
            this.local_config_button.TabStop = false;
            this.local_config_button.Text = "Local Config";
            this.local_config_button.UseVisualStyleBackColor = true;
            this.local_config_button.Click += new System.EventHandler(this.local_config_button_Click);
            // 
            // groupBox2
            // 
            this.groupBox2.AutoSize = true;
            this.groupBox2.Location = new System.Drawing.Point(2, 2);
            this.groupBox2.Name = "groupBox2";
            this.groupBox2.Size = new System.Drawing.Size(1060, 280);
            this.groupBox2.TabIndex = 1;
            this.groupBox2.TabStop = false;
            // 
            // listViewLogInfo
            // 
            this.listViewLogInfo.Columns.AddRange(new System.Windows.Forms.ColumnHeader[] {
            this.columnHeader1,
            this.log_time,
            this.log_info});
            this.listViewLogInfo.FullRowSelect = true;
            this.listViewLogInfo.GridLines = true;
            this.listViewLogInfo.Location = new System.Drawing.Point(2, 288);
            this.listViewLogInfo.Name = "listViewLogInfo";
            this.listViewLogInfo.Size = new System.Drawing.Size(1060, 344);
            this.listViewLogInfo.TabIndex = 2;
            this.listViewLogInfo.UseCompatibleStateImageBehavior = false;
            this.listViewLogInfo.View = System.Windows.Forms.View.Details;
            // 
            // columnHeader1
            // 
            this.columnHeader1.Width = 1;
            // 
            // log_time
            // 
            this.log_time.Text = "Time";
            this.log_time.TextAlign = System.Windows.Forms.HorizontalAlignment.Center;
            this.log_time.Width = 180;
            // 
            // log_info
            // 
            this.log_info.Text = "Log Information";
            this.log_info.Width = 875;
            // 
            // HPNetSDKDemo
            // 
            this.AutoScaleDimensions = new System.Drawing.SizeF(6F, 12F);
            this.AutoScaleMode = System.Windows.Forms.AutoScaleMode.Font;
            this.ClientSize = new System.Drawing.Size(1246, 644);
            this.Controls.Add(this.listViewLogInfo);
            this.Controls.Add(this.groupBox2);
            this.Controls.Add(this.groupBox1);
            this.Name = "HPNetSDKDemo";
            this.Text = "HPNetSDKDemo";
            this.FormClosing += new System.Windows.Forms.FormClosingEventHandler(this.DemoFormClosing);
            this.Load += new System.EventHandler(this.HPNetSDKDemo_Load);
            this.groupBox1.ResumeLayout(false);
            this.ResumeLayout(false);
            this.PerformLayout();

        }

        #endregion

        private System.Windows.Forms.GroupBox groupBox1;
        private System.Windows.Forms.GroupBox groupBox2;
        private System.Windows.Forms.Button download_button;
        private System.Windows.Forms.Button playback_button;
        private System.Windows.Forms.Button preview_button;
        private System.Windows.Forms.Button local_config_button;
        private System.Windows.Forms.ListView listViewLogInfo;
        private System.Windows.Forms.ColumnHeader columnHeader1;
        private System.Windows.Forms.ColumnHeader log_time;
        private System.Windows.Forms.ColumnHeader log_info;
        private System.Windows.Forms.Button button_talk_stream;
    }
}

