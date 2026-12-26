namespace HPNetSDKDemo
{
    partial class VoiceTalkStreamTransport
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
            this.groupBox_PreConfig = new System.Windows.Forms.GroupBox();
            this.button_start_voicetalk = new System.Windows.Forms.Button();
            this.button_send_stream = new System.Windows.Forms.Button();
            this.button_stop_voicetalk = new System.Windows.Forms.Button();
            this.dev_serial_label = new System.Windows.Forms.Label();
            this.dev_serial_input = new System.Windows.Forms.TextBox();
            this.label1 = new System.Windows.Forms.Label();
            this.channelNoBox = new System.Windows.Forms.TextBox();
            this.SuspendLayout();
            // 
            // groupBox_PreConfig
            // 
            this.groupBox_PreConfig.Location = new System.Drawing.Point(10, 41);
            this.groupBox_PreConfig.Name = "groupBox_PreConfig";
            this.groupBox_PreConfig.Size = new System.Drawing.Size(681, 222);
            this.groupBox_PreConfig.TabIndex = 7;
            this.groupBox_PreConfig.TabStop = false;
            // 
            // button_start_voicetalk
            // 
            this.button_start_voicetalk.CausesValidation = false;
            this.button_start_voicetalk.DialogResult = System.Windows.Forms.DialogResult.Cancel;
            this.button_start_voicetalk.Location = new System.Drawing.Point(780, 13);
            this.button_start_voicetalk.Name = "button_start_voicetalk";
            this.button_start_voicetalk.Size = new System.Drawing.Size(194, 46);
            this.button_start_voicetalk.TabIndex = 8;
            this.button_start_voicetalk.Text = "Start voice talk stream transport";
            this.button_start_voicetalk.UseVisualStyleBackColor = true;
            this.button_start_voicetalk.Click += new System.EventHandler(this.button_start_voice_talk_Click);
            // 
            // button_send_stream
            // 
            this.button_send_stream.Location = new System.Drawing.Point(780, 217);
            this.button_send_stream.Name = "button_send_stream";
            this.button_send_stream.Size = new System.Drawing.Size(194, 46);
            this.button_send_stream.TabIndex = 34;
            this.button_send_stream.Text = "Send Stream";
            this.button_send_stream.UseVisualStyleBackColor = true;
            this.button_send_stream.Click += new System.EventHandler(this.button_send_stream_Click);
            // 
            // button_stop_voicetalk
            // 
            this.button_stop_voicetalk.Location = new System.Drawing.Point(780, 92);
            this.button_stop_voicetalk.Name = "button_stop_voicetalk";
            this.button_stop_voicetalk.Size = new System.Drawing.Size(194, 46);
            this.button_stop_voicetalk.TabIndex = 41;
            this.button_stop_voicetalk.Text = "Stop voice talk stream transport";
            this.button_stop_voicetalk.UseVisualStyleBackColor = true;
            this.button_stop_voicetalk.Click += new System.EventHandler(this.button_stop_voicetalk_Click);
            // 
            // dev_serial_label
            // 
            this.dev_serial_label.AutoSize = true;
            this.dev_serial_label.Location = new System.Drawing.Point(8, 13);
            this.dev_serial_label.Name = "dev_serial_label";
            this.dev_serial_label.Size = new System.Drawing.Size(125, 12);
            this.dev_serial_label.TabIndex = 43;
            this.dev_serial_label.Text = "Device serial number";
            // 
            // dev_serial_input
            // 
            this.dev_serial_input.Location = new System.Drawing.Point(139, 11);
            this.dev_serial_input.Name = "dev_serial_input";
            this.dev_serial_input.Size = new System.Drawing.Size(143, 21);
            this.dev_serial_input.TabIndex = 42;
            // 
            // label1
            // 
            this.label1.AutoSize = true;
            this.label1.ForeColor = System.Drawing.Color.MidnightBlue;
            this.label1.Location = new System.Drawing.Point(304, 13);
            this.label1.Name = "label1";
            this.label1.Size = new System.Drawing.Size(65, 12);
            this.label1.TabIndex = 44;
            this.label1.Text = "channelNo:";
            // 
            // channelNoBox
            // 
            this.channelNoBox.Location = new System.Drawing.Point(369, 10);
            this.channelNoBox.Name = "channelNoBox";
            this.channelNoBox.Size = new System.Drawing.Size(100, 21);
            this.channelNoBox.TabIndex = 45;
            // 
            // VoiceTalkStreamTransport
            // 
            this.AutoScaleDimensions = new System.Drawing.SizeF(6F, 12F);
            this.AutoScaleMode = System.Windows.Forms.AutoScaleMode.Font;
            this.Controls.Add(this.channelNoBox);
            this.Controls.Add(this.label1);
            this.Controls.Add(this.dev_serial_label);
            this.Controls.Add(this.dev_serial_input);
            this.Controls.Add(this.button_stop_voicetalk);
            this.Controls.Add(this.button_send_stream);
            this.Controls.Add(this.button_start_voicetalk);
            this.Controls.Add(this.groupBox_PreConfig);
            this.Name = "VoiceTalkStreamTransport";
            this.Size = new System.Drawing.Size(1054, 295);
            this.Load += new System.EventHandler(this.Voicetalk_Load);
            this.ResumeLayout(false);
            this.PerformLayout();

        }

        #endregion
        private System.Windows.Forms.GroupBox groupBox_PreConfig;
        private System.Windows.Forms.Button button_start_voicetalk;
        private System.Windows.Forms.Button button_send_stream;
        private System.Windows.Forms.Button button_stop_voicetalk;
        private System.Windows.Forms.Label dev_serial_label;
        private System.Windows.Forms.TextBox dev_serial_input;
        private System.Windows.Forms.Label label1;
        private System.Windows.Forms.TextBox channelNoBox;
    }
}
