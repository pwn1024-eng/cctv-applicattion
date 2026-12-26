namespace HPNetSDKDemo
{
    partial class LocalConfig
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
            this.groupBox1 = new System.Windows.Forms.GroupBox();
            this.btnPlatFormConfig = new System.Windows.Forms.Button();
            this.textPlatFormAddr = new System.Windows.Forms.TextBox();
            this.label1 = new System.Windows.Forms.Label();
            this.groupBox2 = new System.Windows.Forms.GroupBox();
            this.btnBrowse = new System.Windows.Forms.Button();
            this.btnLogConfig = new System.Windows.Forms.Button();
            this.textLogPath = new System.Windows.Forms.TextBox();
            this.label5 = new System.Windows.Forms.Label();
            this.cmbLogLevel = new System.Windows.Forms.ComboBox();
            this.label4 = new System.Windows.Forms.Label();
            this.groupBox3 = new System.Windows.Forms.GroupBox();
            this.btnARCConfig = new System.Windows.Forms.Button();
            this.textARCKey = new System.Windows.Forms.TextBox();
            this.textARCID = new System.Windows.Forms.TextBox();
            this.label3 = new System.Windows.Forms.Label();
            this.label2 = new System.Windows.Forms.Label();
            this.groupBox1.SuspendLayout();
            this.groupBox2.SuspendLayout();
            this.groupBox3.SuspendLayout();
            this.SuspendLayout();
            // 
            // groupBox1
            // 
            this.groupBox1.Controls.Add(this.btnPlatFormConfig);
            this.groupBox1.Controls.Add(this.textPlatFormAddr);
            this.groupBox1.Controls.Add(this.label1);
            this.groupBox1.Location = new System.Drawing.Point(132, 46);
            this.groupBox1.Name = "groupBox1";
            this.groupBox1.Size = new System.Drawing.Size(773, 100);
            this.groupBox1.TabIndex = 0;
            this.groupBox1.TabStop = false;
            this.groupBox1.Text = "Platform Configuration";
            // 
            // btnPlatFormConfig
            // 
            this.btnPlatFormConfig.Location = new System.Drawing.Point(696, 34);
            this.btnPlatFormConfig.Name = "btnPlatFormConfig";
            this.btnPlatFormConfig.Size = new System.Drawing.Size(75, 23);
            this.btnPlatFormConfig.TabIndex = 2;
            this.btnPlatFormConfig.TabStop = false;
            this.btnPlatFormConfig.Text = "Save";
            this.btnPlatFormConfig.UseVisualStyleBackColor = true;
            this.btnPlatFormConfig.Click += new System.EventHandler(this.btnPlatFormConfig_Click);
            // 
            // textPlatFormAddr
            // 
            this.textPlatFormAddr.Location = new System.Drawing.Point(136, 36);
            this.textPlatFormAddr.Name = "textPlatFormAddr";
            this.textPlatFormAddr.Size = new System.Drawing.Size(363, 21);
            this.textPlatFormAddr.TabIndex = 1;
            // 
            // label1
            // 
            this.label1.AutoSize = true;
            this.label1.Location = new System.Drawing.Point(41, 40);
            this.label1.Name = "label1";
            this.label1.Size = new System.Drawing.Size(89, 12);
            this.label1.TabIndex = 0;
            this.label1.Text = "Platform Addr:";
            // 
            // groupBox2
            // 
            this.groupBox2.Controls.Add(this.btnBrowse);
            this.groupBox2.Controls.Add(this.btnLogConfig);
            this.groupBox2.Controls.Add(this.textLogPath);
            this.groupBox2.Controls.Add(this.label5);
            this.groupBox2.Controls.Add(this.cmbLogLevel);
            this.groupBox2.Controls.Add(this.label4);
            this.groupBox2.Location = new System.Drawing.Point(132, 313);
            this.groupBox2.Name = "groupBox2";
            this.groupBox2.Size = new System.Drawing.Size(773, 132);
            this.groupBox2.TabIndex = 1;
            this.groupBox2.TabStop = false;
            this.groupBox2.Text = "HPNetSDK Log Configuration";
            // 
            // btnBrowse
            // 
            this.btnBrowse.Location = new System.Drawing.Point(424, 82);
            this.btnBrowse.Name = "btnBrowse";
            this.btnBrowse.Size = new System.Drawing.Size(75, 23);
            this.btnBrowse.TabIndex = 7;
            this.btnBrowse.TabStop = false;
            this.btnBrowse.Text = "Browse";
            this.btnBrowse.UseVisualStyleBackColor = true;
            this.btnBrowse.Click += new System.EventHandler(this.btnBrowse_Click);
            // 
            // btnLogConfig
            // 
            this.btnLogConfig.Location = new System.Drawing.Point(696, 65);
            this.btnLogConfig.Name = "btnLogConfig";
            this.btnLogConfig.Size = new System.Drawing.Size(75, 23);
            this.btnLogConfig.TabIndex = 6;
            this.btnLogConfig.TabStop = false;
            this.btnLogConfig.Text = "Save";
            this.btnLogConfig.UseVisualStyleBackColor = true;
            this.btnLogConfig.Click += new System.EventHandler(this.btnLogConfig_Click);
            // 
            // textLogPath
            // 
            this.textLogPath.Location = new System.Drawing.Point(82, 83);
            this.textLogPath.Name = "textLogPath";
            this.textLogPath.Size = new System.Drawing.Size(343, 21);
            this.textLogPath.TabIndex = 5;
            // 
            // label5
            // 
            this.label5.AutoSize = true;
            this.label5.Location = new System.Drawing.Point(41, 86);
            this.label5.Name = "label5";
            this.label5.Size = new System.Drawing.Size(35, 12);
            this.label5.TabIndex = 4;
            this.label5.Text = "Path:";
            // 
            // cmbLogLevel
            // 
            this.cmbLogLevel.DropDownStyle = System.Windows.Forms.ComboBoxStyle.DropDownList;
            this.cmbLogLevel.FormattingEnabled = true;
            this.cmbLogLevel.Items.AddRange(new object[] {
            "CLOSE",
            "DEBUG",
            "WARN",
            "ERROR"});
            this.cmbLogLevel.Location = new System.Drawing.Point(88, 39);
            this.cmbLogLevel.Name = "cmbLogLevel";
            this.cmbLogLevel.Size = new System.Drawing.Size(88, 20);
            this.cmbLogLevel.TabIndex = 3;
            // 
            // label4
            // 
            this.label4.AutoSize = true;
            this.label4.Location = new System.Drawing.Point(41, 42);
            this.label4.Name = "label4";
            this.label4.Size = new System.Drawing.Size(41, 12);
            this.label4.TabIndex = 2;
            this.label4.Text = "Level:";
            // 
            // groupBox3
            // 
            this.groupBox3.Controls.Add(this.btnARCConfig);
            this.groupBox3.Controls.Add(this.textARCKey);
            this.groupBox3.Controls.Add(this.textARCID);
            this.groupBox3.Controls.Add(this.label3);
            this.groupBox3.Controls.Add(this.label2);
            this.groupBox3.Location = new System.Drawing.Point(132, 165);
            this.groupBox3.Name = "groupBox3";
            this.groupBox3.Size = new System.Drawing.Size(773, 124);
            this.groupBox3.TabIndex = 2;
            this.groupBox3.TabStop = false;
            this.groupBox3.Text = "ARC Configuration";
            // 
            // btnARCConfig
            // 
            this.btnARCConfig.Location = new System.Drawing.Point(696, 50);
            this.btnARCConfig.Name = "btnARCConfig";
            this.btnARCConfig.Size = new System.Drawing.Size(75, 23);
            this.btnARCConfig.TabIndex = 5;
            this.btnARCConfig.TabStop = false;
            this.btnARCConfig.Text = "Save";
            this.btnARCConfig.UseVisualStyleBackColor = true;
            this.btnARCConfig.Click += new System.EventHandler(this.btnARCConfig_Click);
            // 
            // textARCKey
            // 
            this.textARCKey.Location = new System.Drawing.Point(365, 52);
            this.textARCKey.Name = "textARCKey";
            this.textARCKey.Size = new System.Drawing.Size(134, 21);
            this.textARCKey.TabIndex = 4;
            // 
            // textARCID
            // 
            this.textARCID.Location = new System.Drawing.Point(95, 52);
            this.textARCID.Name = "textARCID";
            this.textARCID.Size = new System.Drawing.Size(133, 21);
            this.textARCID.TabIndex = 3;
            // 
            // label3
            // 
            this.label3.AutoSize = true;
            this.label3.Location = new System.Drawing.Point(288, 56);
            this.label3.Name = "label3";
            this.label3.Size = new System.Drawing.Size(71, 12);
            this.label3.TabIndex = 2;
            this.label3.Text = "App Secret:";
            // 
            // label2
            // 
            this.label2.AutoSize = true;
            this.label2.Location = new System.Drawing.Point(41, 56);
            this.label2.Name = "label2";
            this.label2.Size = new System.Drawing.Size(53, 12);
            this.label2.TabIndex = 1;
            this.label2.Text = "App Key:";
            // 
            // LocalConfig
            // 
            this.AutoScaleDimensions = new System.Drawing.SizeF(6F, 12F);
            this.AutoScaleMode = System.Windows.Forms.AutoScaleMode.Font;
            this.Controls.Add(this.groupBox3);
            this.Controls.Add(this.groupBox2);
            this.Controls.Add(this.groupBox1);
            this.Name = "LocalConfig";
            this.Size = new System.Drawing.Size(1060, 503);
            this.Load += new System.EventHandler(this.LocalConfig_Load);
            this.groupBox1.ResumeLayout(false);
            this.groupBox1.PerformLayout();
            this.groupBox2.ResumeLayout(false);
            this.groupBox2.PerformLayout();
            this.groupBox3.ResumeLayout(false);
            this.groupBox3.PerformLayout();
            this.ResumeLayout(false);

        }

        #endregion

        private System.Windows.Forms.GroupBox groupBox1;
        private System.Windows.Forms.Button btnPlatFormConfig;
        private System.Windows.Forms.TextBox textPlatFormAddr;
        private System.Windows.Forms.Label label1;
        private System.Windows.Forms.GroupBox groupBox2;
        private System.Windows.Forms.Button btnBrowse;
        private System.Windows.Forms.Button btnLogConfig;
        private System.Windows.Forms.TextBox textLogPath;
        private System.Windows.Forms.Label label5;
        private System.Windows.Forms.ComboBox cmbLogLevel;
        private System.Windows.Forms.Label label4;
        private System.Windows.Forms.GroupBox groupBox3;
        private System.Windows.Forms.Button btnARCConfig;
        private System.Windows.Forms.TextBox textARCKey;
        private System.Windows.Forms.TextBox textARCID;
        private System.Windows.Forms.Label label3;
        private System.Windows.Forms.Label label2;
    }
}
