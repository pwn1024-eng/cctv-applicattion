using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Windows.Forms;

namespace HPNetSDKDemo
{
    //开启双缓冲
    class MyPanel : Panel
    {
        public MyPanel()
        {
            SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw | ControlStyles.SupportsTransparentBackColor, true);
        }
    }

    partial class Playback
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
            this.playback_panel_review1 = new System.Windows.Forms.Panel();
            this.label2 = new System.Windows.Forms.Label();
            this.playback_panel_review2 = new System.Windows.Forms.Panel();
            this.label3 = new System.Windows.Forms.Label();
            this.groupBox_playback_PreConfig = new System.Windows.Forms.GroupBox();
            this.playback_panel_review3 = new System.Windows.Forms.Panel();
            this.label5 = new System.Windows.Forms.Label();
            this.playback_panel_review4 = new System.Windows.Forms.Panel();
            this.label6 = new System.Windows.Forms.Label();
            this.groupBox_playback = new System.Windows.Forms.GroupBox();
            this.button1 = new System.Windows.Forms.Button();
            this.panel4 = new System.Windows.Forms.Panel();
            this.panel3 = new System.Windows.Forms.Panel();
            this.panel2 = new System.Windows.Forms.Panel();
            this.panel1 = new System.Windows.Forms.Panel();
            this.button_playback_sound = new System.Windows.Forms.Button();
            this.set_scale_button = new System.Windows.Forms.Button();
            this.scale_cmb = new System.Windows.Forms.ComboBox();
            this.label4 = new System.Windows.Forms.Label();
            this.button_pause = new System.Windows.Forms.Button();
            this.textPlayBackVideoKey = new System.Windows.Forms.TextBox();
            this.label1 = new System.Windows.Forms.Label();
            this.button_start_playback = new System.Windows.Forms.Button();
            this.panel_review5 = new System.Windows.Forms.Panel();
            this.playback_panel_review1.SuspendLayout();
            this.playback_panel_review2.SuspendLayout();
            this.playback_panel_review3.SuspendLayout();
            this.playback_panel_review4.SuspendLayout();
            this.groupBox_playback.SuspendLayout();
            this.panel4.SuspendLayout();
            this.panel3.SuspendLayout();
            this.panel2.SuspendLayout();
            this.panel1.SuspendLayout();
            this.SuspendLayout();
            // 
            // playback_panel_review1
            // 
            this.playback_panel_review1.Controls.Add(this.label2);
            this.playback_panel_review1.Location = new System.Drawing.Point(2, 2);
            this.playback_panel_review1.Name = "playback_panel_review1";
            this.playback_panel_review1.Size = new System.Drawing.Size(167, 126);
            this.playback_panel_review1.TabIndex = 16;
            this.playback_panel_review1.Click += new System.EventHandler(this.playback_panel_review1_Click);
            this.playback_panel_review1.DoubleClick += new System.EventHandler(this.playback_panel_review1_DoubleClick);
            // 
            // label2
            // 
            this.label2.AutoSize = true;
            this.label2.Font = new System.Drawing.Font("SimSun", 11.25F, System.Drawing.FontStyle.Regular, System.Drawing.GraphicsUnit.Point, ((byte)(134)));
            this.label2.Location = new System.Drawing.Point(1, 1);
            this.label2.Name = "label2";
            this.label2.Size = new System.Drawing.Size(15, 15);
            this.label2.TabIndex = 0;
            this.label2.Text = "1";
            // 
            // playback_panel_review2
            // 
            this.playback_panel_review2.Controls.Add(this.label3);
            this.playback_panel_review2.Location = new System.Drawing.Point(2, 2);
            this.playback_panel_review2.Name = "playback_panel_review2";
            this.playback_panel_review2.Size = new System.Drawing.Size(165, 126);
            this.playback_panel_review2.TabIndex = 17;
            this.playback_panel_review2.Click += new System.EventHandler(this.playback_panel_review2_Click);
            this.playback_panel_review2.DoubleClick += new System.EventHandler(this.playback_panel_review2_DoubleClick);
            // 
            // label3
            // 
            this.label3.AutoSize = true;
            this.label3.Font = new System.Drawing.Font("SimSun", 11.25F, System.Drawing.FontStyle.Regular, System.Drawing.GraphicsUnit.Point, ((byte)(134)));
            this.label3.Location = new System.Drawing.Point(3, 2);
            this.label3.Name = "label3";
            this.label3.Size = new System.Drawing.Size(15, 15);
            this.label3.TabIndex = 1;
            this.label3.Text = "2";
            // 
            // groupBox_playback_PreConfig
            // 
            this.groupBox_playback_PreConfig.Location = new System.Drawing.Point(6, 3);
            this.groupBox_playback_PreConfig.Name = "groupBox_playback_PreConfig";
            this.groupBox_playback_PreConfig.Size = new System.Drawing.Size(538, 276);
            this.groupBox_playback_PreConfig.TabIndex = 7;
            this.groupBox_playback_PreConfig.TabStop = false;
            // 
            // playback_panel_review3
            // 
            this.playback_panel_review3.Controls.Add(this.label5);
            this.playback_panel_review3.Location = new System.Drawing.Point(2, 2);
            this.playback_panel_review3.Name = "playback_panel_review3";
            this.playback_panel_review3.Size = new System.Drawing.Size(167, 126);
            this.playback_panel_review3.TabIndex = 17;
            this.playback_panel_review3.Click += new System.EventHandler(this.playback_panel_review3_Click);
            this.playback_panel_review3.DoubleClick += new System.EventHandler(this.playback_panel_review3_DoubleClick);
            // 
            // label5
            // 
            this.label5.AutoSize = true;
            this.label5.Font = new System.Drawing.Font("SimSun", 11.25F, System.Drawing.FontStyle.Regular, System.Drawing.GraphicsUnit.Point, ((byte)(134)));
            this.label5.Location = new System.Drawing.Point(3, 3);
            this.label5.Name = "label5";
            this.label5.Size = new System.Drawing.Size(15, 15);
            this.label5.TabIndex = 2;
            this.label5.Text = "3";
            // 
            // playback_panel_review4
            // 
            this.playback_panel_review4.Controls.Add(this.label6);
            this.playback_panel_review4.Location = new System.Drawing.Point(2, 2);
            this.playback_panel_review4.Name = "playback_panel_review4";
            this.playback_panel_review4.Size = new System.Drawing.Size(165, 126);
            this.playback_panel_review4.TabIndex = 17;
            this.playback_panel_review4.Click += new System.EventHandler(this.playback_panel_review4_Click);
            this.playback_panel_review4.DoubleClick += new System.EventHandler(this.playback_panel_review4_DoubleClick);
            // 
            // label6
            // 
            this.label6.AutoSize = true;
            this.label6.Font = new System.Drawing.Font("SimSun", 11.25F, System.Drawing.FontStyle.Regular, System.Drawing.GraphicsUnit.Point, ((byte)(134)));
            this.label6.Location = new System.Drawing.Point(3, 3);
            this.label6.Name = "label6";
            this.label6.Size = new System.Drawing.Size(15, 15);
            this.label6.TabIndex = 3;
            this.label6.Text = "4";
            // 
            // groupBox_playback
            // 
            this.groupBox_playback.Controls.Add(this.button1);
            this.groupBox_playback.Controls.Add(this.panel4);
            this.groupBox_playback.Controls.Add(this.panel3);
            this.groupBox_playback.Controls.Add(this.panel2);
            this.groupBox_playback.Controls.Add(this.panel1);
            this.groupBox_playback.Controls.Add(this.button_playback_sound);
            this.groupBox_playback.Controls.Add(this.set_scale_button);
            this.groupBox_playback.Controls.Add(this.scale_cmb);
            this.groupBox_playback.Controls.Add(this.label4);
            this.groupBox_playback.Controls.Add(this.button_pause);
            this.groupBox_playback.Controls.Add(this.textPlayBackVideoKey);
            this.groupBox_playback.Controls.Add(this.label1);
            this.groupBox_playback.Controls.Add(this.button_start_playback);
            this.groupBox_playback.Location = new System.Drawing.Point(548, 3);
            this.groupBox_playback.Name = "groupBox_playback";
            this.groupBox_playback.Size = new System.Drawing.Size(509, 282);
            this.groupBox_playback.TabIndex = 6;
            this.groupBox_playback.TabStop = false;
            // 
            // button1
            // 
            this.button1.Location = new System.Drawing.Point(348, 192);
            this.button1.Name = "button1";
            this.button1.Size = new System.Drawing.Size(154, 23);
            this.button1.TabIndex = 33;
            this.button1.Text = "ManualSnap";
            this.button1.UseVisualStyleBackColor = true;
            this.button1.Click += new System.EventHandler(this.button1_Click);
            // 
            // panel4
            // 
            this.panel4.Controls.Add(this.playback_panel_review4);
            this.panel4.Location = new System.Drawing.Point(175, 142);
            this.panel4.Name = "panel4";
            this.panel4.Size = new System.Drawing.Size(171, 132);
            this.panel4.TabIndex = 32;
            this.panel4.Paint += new System.Windows.Forms.PaintEventHandler(this.panel4_Paint);
            // 
            // panel3
            // 
            this.panel3.Controls.Add(this.playback_panel_review3);
            this.panel3.Location = new System.Drawing.Point(2, 142);
            this.panel3.Name = "panel3";
            this.panel3.Size = new System.Drawing.Size(173, 132);
            this.panel3.TabIndex = 31;
            this.panel3.Paint += new System.Windows.Forms.PaintEventHandler(this.panel3_Paint);
            // 
            // panel2
            // 
            this.panel2.Controls.Add(this.playback_panel_review2);
            this.panel2.Location = new System.Drawing.Point(175, 10);
            this.panel2.Name = "panel2";
            this.panel2.Size = new System.Drawing.Size(171, 132);
            this.panel2.TabIndex = 31;
            this.panel2.Paint += new System.Windows.Forms.PaintEventHandler(this.panel2_Paint);
            // 
            // panel1
            // 
            this.panel1.Controls.Add(this.playback_panel_review1);
            this.panel1.Location = new System.Drawing.Point(2, 10);
            this.panel1.Name = "panel1";
            this.panel1.Size = new System.Drawing.Size(173, 132);
            this.panel1.TabIndex = 30;
            this.panel1.Paint += new System.Windows.Forms.PaintEventHandler(this.panel1_Paint);
            // 
            // button_playback_sound
            // 
            this.button_playback_sound.Location = new System.Drawing.Point(349, 118);
            this.button_playback_sound.Name = "button_playback_sound";
            this.button_playback_sound.Size = new System.Drawing.Size(154, 23);
            this.button_playback_sound.TabIndex = 29;
            this.button_playback_sound.Text = "Audio On";
            this.button_playback_sound.UseVisualStyleBackColor = true;
            this.button_playback_sound.Click += new System.EventHandler(this.button_playback_sound_Click);
            // 
            // set_scale_button
            // 
            this.set_scale_button.Location = new System.Drawing.Point(468, 234);
            this.set_scale_button.Name = "set_scale_button";
            this.set_scale_button.Size = new System.Drawing.Size(35, 23);
            this.set_scale_button.TabIndex = 28;
            this.set_scale_button.Text = "Set";
            this.set_scale_button.UseVisualStyleBackColor = true;
            this.set_scale_button.Click += new System.EventHandler(this.set_scale_button_Click);
            // 
            // scale_cmb
            // 
            this.scale_cmb.DropDownStyle = System.Windows.Forms.ComboBoxStyle.DropDownList;
            this.scale_cmb.Font = new System.Drawing.Font("NSimSun", 10.5F, System.Drawing.FontStyle.Regular, System.Drawing.GraphicsUnit.Point, ((byte)(134)));
            this.scale_cmb.FormattingEnabled = true;
            this.scale_cmb.Items.AddRange(new object[] {
            "16X",
            "8X",
            "4X",
            "2X",
            "1X",
            "1/2X",
            "1/4X",
            "1/8X",
            "1/16X"});
            this.scale_cmb.Location = new System.Drawing.Point(387, 235);
            this.scale_cmb.Name = "scale_cmb";
            this.scale_cmb.Size = new System.Drawing.Size(78, 22);
            this.scale_cmb.TabIndex = 27;
            // 
            // label4
            // 
            this.label4.AutoSize = true;
            this.label4.Font = new System.Drawing.Font("SimSun", 9F, System.Drawing.FontStyle.Regular, System.Drawing.GraphicsUnit.Point, ((byte)(134)));
            this.label4.Location = new System.Drawing.Point(347, 240);
            this.label4.Name = "label4";
            this.label4.Size = new System.Drawing.Size(41, 12);
            this.label4.TabIndex = 26;
            this.label4.Text = "Speed:";
            // 
            // button_pause
            // 
            this.button_pause.Location = new System.Drawing.Point(348, 154);
            this.button_pause.Name = "button_pause";
            this.button_pause.Size = new System.Drawing.Size(154, 23);
            this.button_pause.TabIndex = 25;
            this.button_pause.Text = "Pause";
            this.button_pause.UseVisualStyleBackColor = true;
            this.button_pause.Click += new System.EventHandler(this.button_pause_Click);
            // 
            // textPlayBackVideoKey
            // 
            this.textPlayBackVideoKey.Location = new System.Drawing.Point(438, 32);
            this.textPlayBackVideoKey.Name = "textPlayBackVideoKey";
            this.textPlayBackVideoKey.Size = new System.Drawing.Size(65, 21);
            this.textPlayBackVideoKey.TabIndex = 15;
            this.textPlayBackVideoKey.UseSystemPasswordChar = true;
            // 
            // label1
            // 
            this.label1.AutoSize = true;
            this.label1.Font = new System.Drawing.Font("SimSun", 9F, System.Drawing.FontStyle.Regular, System.Drawing.GraphicsUnit.Point, ((byte)(134)));
            this.label1.Location = new System.Drawing.Point(347, 35);
            this.label1.Name = "label1";
            this.label1.Size = new System.Drawing.Size(95, 12);
            this.label1.TabIndex = 14;
            this.label1.Text = "Encryption Key:";
            // 
            // button_start_playback
            // 
            this.button_start_playback.CausesValidation = false;
            this.button_start_playback.DialogResult = System.Windows.Forms.DialogResult.Cancel;
            this.button_start_playback.Location = new System.Drawing.Point(349, 83);
            this.button_start_playback.Name = "button_start_playback";
            this.button_start_playback.Size = new System.Drawing.Size(154, 23);
            this.button_start_playback.TabIndex = 0;
            this.button_start_playback.Text = "Start Playback";
            this.button_start_playback.UseVisualStyleBackColor = true;
            this.button_start_playback.Click += new System.EventHandler(this.button_start_playback_Click);
            // 
            // panel_review5
            // 
            this.panel_review5.Location = new System.Drawing.Point(548, 9);
            this.panel_review5.Name = "panel_review5";
            this.panel_review5.Size = new System.Drawing.Size(341, 268);
            this.panel_review5.TabIndex = 19;
            // 
            // Playback
            // 
            this.AutoScaleDimensions = new System.Drawing.SizeF(6F, 12F);
            this.AutoScaleMode = System.Windows.Forms.AutoScaleMode.Font;
            this.BackColor = System.Drawing.SystemColors.ControlLightLight;
            this.Controls.Add(this.panel_review5);
            this.Controls.Add(this.groupBox_playback_PreConfig);
            this.Controls.Add(this.groupBox_playback);
            this.Name = "Playback";
            this.Size = new System.Drawing.Size(1060, 293);
            this.Load += new System.EventHandler(this.Playback_Load);
            this.playback_panel_review1.ResumeLayout(false);
            this.playback_panel_review1.PerformLayout();
            this.playback_panel_review2.ResumeLayout(false);
            this.playback_panel_review2.PerformLayout();
            this.playback_panel_review3.ResumeLayout(false);
            this.playback_panel_review3.PerformLayout();
            this.playback_panel_review4.ResumeLayout(false);
            this.playback_panel_review4.PerformLayout();
            this.groupBox_playback.ResumeLayout(false);
            this.groupBox_playback.PerformLayout();
            this.panel4.ResumeLayout(false);
            this.panel3.ResumeLayout(false);
            this.panel2.ResumeLayout(false);
            this.panel1.ResumeLayout(false);
            this.ResumeLayout(false);

        }

        #endregion
        private System.Windows.Forms.GroupBox groupBox_playback_PreConfig;
        private System.Windows.Forms.GroupBox groupBox_playback;
        private System.Windows.Forms.Panel playback_panel_review4;
        private System.Windows.Forms.Panel playback_panel_review2;
        private System.Windows.Forms.Panel playback_panel_review3;
        private System.Windows.Forms.Panel playback_panel_review1;
        private System.Windows.Forms.TextBox textPlayBackVideoKey;
        private System.Windows.Forms.Label label1;
        private System.Windows.Forms.Button button_start_playback;
        private System.Windows.Forms.Label label4;
        private System.Windows.Forms.Button button_pause;
        private System.Windows.Forms.ComboBox scale_cmb;
        private System.Windows.Forms.Button set_scale_button;
        private System.Windows.Forms.Button button_playback_sound;
        private System.Windows.Forms.Label label6;
        private System.Windows.Forms.Label label3;
        private System.Windows.Forms.Label label5;
        private System.Windows.Forms.Label label2;
        private System.Windows.Forms.Panel panel1;
        private System.Windows.Forms.Panel panel4;
        private System.Windows.Forms.Panel panel3;
        private System.Windows.Forms.Panel panel2;
        private System.Windows.Forms.Button button1;
        private Panel panel_review5;
    }
}
