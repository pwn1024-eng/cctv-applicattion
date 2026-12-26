namespace HPNetSDKDemo.pubilc
{
    partial class ChannelInput
    {
        /// <summary> 
        /// 必需的设计器变量。
        /// </summary>
        private System.ComponentModel.IContainer components = null;

        /// <summary> 
        /// 清理所有正在使用的资源。
        /// </summary>
        /// <param name="disposing">如果应释放托管资源，为 true；否则为 false。</param>
        protected override void Dispose(bool disposing)
        {
            if (disposing && (components != null))
            {
                components.Dispose();
            }
            base.Dispose(disposing);
        }

        #region 组件设计器生成的代码

        /// <summary> 
        /// 设计器支持所需的方法 - 不要修改
        /// 使用代码编辑器修改此方法的内容。
        /// </summary>
        private void InitializeComponent()
        {
            this.label1 = new System.Windows.Forms.Label();
            this.beginChannelNo = new System.Windows.Forms.TextBox();
            this.label2 = new System.Windows.Forms.Label();
            this.endChannelNo = new System.Windows.Forms.TextBox();
            this.SuspendLayout();
            // 
            // label1
            // 
            this.label1.AutoSize = true;
            this.label1.Location = new System.Drawing.Point(18, 30);
            this.label1.Name = "label1";
            this.label1.Size = new System.Drawing.Size(95, 12);
            this.label1.TabIndex = 0;
            this.label1.Text = "Begin channel :";
            // 
            // beginChannelNo
            // 
            this.beginChannelNo.Location = new System.Drawing.Point(124, 21);
            this.beginChannelNo.Name = "beginChannelNo";
            this.beginChannelNo.Size = new System.Drawing.Size(48, 21);
            this.beginChannelNo.TabIndex = 1;
            // 
            // label2
            // 
            this.label2.AutoSize = true;
            this.label2.Location = new System.Drawing.Point(20, 84);
            this.label2.Name = "label2";
            this.label2.Size = new System.Drawing.Size(83, 12);
            this.label2.TabIndex = 2;
            this.label2.Text = "End channel :";
            // 
            // endChannelNo
            // 
            this.endChannelNo.Location = new System.Drawing.Point(124, 74);
            this.endChannelNo.Name = "endChannelNo";
            this.endChannelNo.Size = new System.Drawing.Size(48, 21);
            this.endChannelNo.TabIndex = 3;
            // 
            // ChannelInput
            // 
            this.AutoScaleDimensions = new System.Drawing.SizeF(6F, 12F);
            this.AutoScaleMode = System.Windows.Forms.AutoScaleMode.Font;
            this.Controls.Add(this.endChannelNo);
            this.Controls.Add(this.label2);
            this.Controls.Add(this.beginChannelNo);
            this.Controls.Add(this.label1);
            this.Name = "ChannelInput";
            this.Size = new System.Drawing.Size(218, 131);
            this.ResumeLayout(false);
            this.PerformLayout();

        }

        #endregion

        private System.Windows.Forms.Label label1;
        private System.Windows.Forms.TextBox beginChannelNo;
        private System.Windows.Forms.Label label2;
        private System.Windows.Forms.TextBox endChannelNo;
    }
}
