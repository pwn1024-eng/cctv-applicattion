namespace HPNetSDKDemo
{
    partial class Login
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

        #region Windows Form Designer generated code

        /// <summary>
        /// Required method for Designer support - do not modify
        /// the contents of this method with the code editor.
        /// </summary>
        private void InitializeComponent()
        {
            this.btnLogin = new System.Windows.Forms.Button();
            this.label2 = new System.Windows.Forms.Label();
            this.label3 = new System.Windows.Forms.Label();
            this.textARCID = new System.Windows.Forms.TextBox();
            this.textARCKey = new System.Windows.Forms.TextBox();
            this.textPlatFormAddr = new System.Windows.Forms.TextBox();
            this.label1 = new System.Windows.Forms.Label();
            this.SuspendLayout();
            // 
            // btnLogin
            // 
            this.btnLogin.Location = new System.Drawing.Point(183, 110);
            this.btnLogin.Name = "btnLogin";
            this.btnLogin.Size = new System.Drawing.Size(75, 23);
            this.btnLogin.TabIndex = 2;
            this.btnLogin.Text = "OK";
            this.btnLogin.UseVisualStyleBackColor = true;
            this.btnLogin.Click += new System.EventHandler(this.btnLogin_Click);
            // 
            // label2
            // 
            this.label2.AutoSize = true;
            this.label2.Location = new System.Drawing.Point(43, 72);
            this.label2.Name = "label2";
            this.label2.Size = new System.Drawing.Size(53, 12);
            this.label2.TabIndex = 3;
            this.label2.Text = "API Key:";
            // 
            // label3
            // 
            this.label3.AutoSize = true;
            this.label3.Location = new System.Drawing.Point(233, 70);
            this.label3.Name = "label3";
            this.label3.Size = new System.Drawing.Size(71, 12);
            this.label3.TabIndex = 4;
            this.label3.Text = "API Secret:";
            // 
            // textARCID
            // 
            this.textARCID.Location = new System.Drawing.Point(101, 68);
            this.textARCID.Name = "textARCID";
            this.textARCID.Size = new System.Drawing.Size(104, 21);
            this.textARCID.TabIndex = 5;
            // 
            // textARCKey
            // 
            this.textARCKey.Location = new System.Drawing.Point(297, 65);
            this.textARCKey.Name = "textARCKey";
            this.textARCKey.Size = new System.Drawing.Size(104, 21);
            this.textARCKey.TabIndex = 6;
            this.textARCKey.UseSystemPasswordChar = true;
            // 
            // textPlatFormAddr
            // 
            this.textPlatFormAddr.Location = new System.Drawing.Point(137, 25);
            this.textPlatFormAddr.Name = "textPlatFormAddr";
            this.textPlatFormAddr.Size = new System.Drawing.Size(264, 21);
            this.textPlatFormAddr.TabIndex = 8;
            this.textPlatFormAddr.Text = "https://api.hik-proconnect.com";
            // 
            // label1
            // 
            this.label1.AutoSize = true;
            this.label1.Location = new System.Drawing.Point(43, 29);
            this.label1.Name = "label1";
            this.label1.Size = new System.Drawing.Size(89, 12);
            this.label1.TabIndex = 7;
            this.label1.Text = "Platform Addr:";
            // 
            // Login
            // 
            this.AutoScaleDimensions = new System.Drawing.SizeF(6F, 12F);
            this.AutoScaleMode = System.Windows.Forms.AutoScaleMode.Font;
            this.ClientSize = new System.Drawing.Size(457, 146);
            this.Controls.Add(this.textPlatFormAddr);
            this.Controls.Add(this.label1);
            this.Controls.Add(this.textARCKey);
            this.Controls.Add(this.textARCID);
            this.Controls.Add(this.label3);
            this.Controls.Add(this.label2);
            this.Controls.Add(this.btnLogin);
            this.Name = "Login";
            this.Text = "Login";
            this.ResumeLayout(false);
            this.PerformLayout();

        }

        #endregion
        private System.Windows.Forms.Button btnLogin;
        private System.Windows.Forms.Label label2;
        private System.Windows.Forms.Label label3;
        private System.Windows.Forms.TextBox textARCID;
        private System.Windows.Forms.TextBox textARCKey;
        private System.Windows.Forms.TextBox textPlatFormAddr;
        private System.Windows.Forms.Label label1;
    }
}