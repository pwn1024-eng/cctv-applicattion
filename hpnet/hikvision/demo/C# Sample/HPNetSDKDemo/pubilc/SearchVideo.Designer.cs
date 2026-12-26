namespace HPNetSDKDemo.pubilc
{
    partial class SearchVideo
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
            this.checkBox1 = new System.Windows.Forms.CheckBox();
            this.listSecSearchResult = new System.Windows.Forms.ListView();
            this.no = ((System.Windows.Forms.ColumnHeader)(new System.Windows.Forms.ColumnHeader()));
            this.start_time = ((System.Windows.Forms.ColumnHeader)(new System.Windows.Forms.ColumnHeader()));
            this.end_time = ((System.Windows.Forms.ColumnHeader)(new System.Windows.Forms.ColumnHeader()));
            this.crypt = ((System.Windows.Forms.ColumnHeader)(new System.Windows.Forms.ColumnHeader()));
            this.search_button = new System.Windows.Forms.Button();
            this.dateTimePickerEndTime = new System.Windows.Forms.DateTimePicker();
            this.dateTimePickerEndDate = new System.Windows.Forms.DateTimePicker();
            this.label2 = new System.Windows.Forms.Label();
            this.dateTimePickerTimeStart = new System.Windows.Forms.DateTimePicker();
            this.label3 = new System.Windows.Forms.Label();
            this.dateTimePickerDateStart = new System.Windows.Forms.DateTimePicker();
            this.textBoxChannelNo = new System.Windows.Forms.TextBox();
            this.channelNO_label = new System.Windows.Forms.Label();
            this.deviceSerialBox = new System.Windows.Forms.TextBox();
            this.label4 = new System.Windows.Forms.Label();
            this.groupBox1.SuspendLayout();
            this.SuspendLayout();
            // 
            // groupBox1
            // 
            this.groupBox1.Controls.Add(this.checkBox1);
            this.groupBox1.Controls.Add(this.listSecSearchResult);
            this.groupBox1.Location = new System.Drawing.Point(3, 76);
            this.groupBox1.Name = "groupBox1";
            this.groupBox1.Size = new System.Drawing.Size(529, 197);
            this.groupBox1.TabIndex = 0;
            this.groupBox1.TabStop = false;
            this.groupBox1.Text = "Search Result";
            // 
            // checkBox1
            // 
            this.checkBox1.AutoSize = true;
            this.checkBox1.Location = new System.Drawing.Point(9, 20);
            this.checkBox1.Name = "checkBox1";
            this.checkBox1.Size = new System.Drawing.Size(15, 14);
            this.checkBox1.TabIndex = 51;
            this.checkBox1.UseVisualStyleBackColor = true;
            this.checkBox1.Visible = false;
            // 
            // listSecSearchResult
            // 
            this.listSecSearchResult.CheckBoxes = true;
            this.listSecSearchResult.Columns.AddRange(new System.Windows.Forms.ColumnHeader[] {
            this.no,
            this.start_time,
            this.end_time,
            this.crypt});
            this.listSecSearchResult.FullRowSelect = true;
            this.listSecSearchResult.GridLines = true;
            this.listSecSearchResult.Location = new System.Drawing.Point(2, 14);
            this.listSecSearchResult.MultiSelect = false;
            this.listSecSearchResult.Name = "listSecSearchResult";
            this.listSecSearchResult.Size = new System.Drawing.Size(527, 180);
            this.listSecSearchResult.TabIndex = 50;
            this.listSecSearchResult.UseCompatibleStateImageBehavior = false;
            this.listSecSearchResult.View = System.Windows.Forms.View.Details;
            this.listSecSearchResult.ItemChecked += new System.Windows.Forms.ItemCheckedEventHandler(this.listSecSearchResult_ItemChecked);
            // 
            // no
            // 
            this.no.Text = "";
            this.no.TextAlign = System.Windows.Forms.HorizontalAlignment.Center;
            this.no.Width = 20;
            // 
            // start_time
            // 
            this.start_time.Text = "Start Time";
            this.start_time.TextAlign = System.Windows.Forms.HorizontalAlignment.Center;
            this.start_time.Width = 180;
            // 
            // end_time
            // 
            this.end_time.Text = "End Time";
            this.end_time.TextAlign = System.Windows.Forms.HorizontalAlignment.Center;
            this.end_time.Width = 180;
            // 
            // crypt
            // 
            this.crypt.Text = "Encrypted";
            this.crypt.TextAlign = System.Windows.Forms.HorizontalAlignment.Center;
            this.crypt.Width = 150;
            // 
            // search_button
            // 
            this.search_button.Location = new System.Drawing.Point(473, 6);
            this.search_button.Name = "search_button";
            this.search_button.Size = new System.Drawing.Size(59, 64);
            this.search_button.TabIndex = 51;
            this.search_button.Text = "Search Video";
            this.search_button.UseVisualStyleBackColor = true;
            this.search_button.Click += new System.EventHandler(this.search_button_Click);
            // 
            // dateTimePickerEndTime
            // 
            this.dateTimePickerEndTime.Format = System.Windows.Forms.DateTimePickerFormat.Time;
            this.dateTimePickerEndTime.Location = new System.Drawing.Point(384, 38);
            this.dateTimePickerEndTime.Name = "dateTimePickerEndTime";
            this.dateTimePickerEndTime.ShowUpDown = true;
            this.dateTimePickerEndTime.Size = new System.Drawing.Size(76, 21);
            this.dateTimePickerEndTime.TabIndex = 45;
            // 
            // dateTimePickerEndDate
            // 
            this.dateTimePickerEndDate.CustomFormat = "yyyy-MM-dd";
            this.dateTimePickerEndDate.Format = System.Windows.Forms.DateTimePickerFormat.Custom;
            this.dateTimePickerEndDate.Location = new System.Drawing.Point(304, 38);
            this.dateTimePickerEndDate.Name = "dateTimePickerEndDate";
            this.dateTimePickerEndDate.Size = new System.Drawing.Size(79, 21);
            this.dateTimePickerEndDate.TabIndex = 44;
            // 
            // label2
            // 
            this.label2.AutoSize = true;
            this.label2.Font = new System.Drawing.Font("宋体", 9F, System.Drawing.FontStyle.Regular, System.Drawing.GraphicsUnit.Point, ((byte)(134)));
            this.label2.Location = new System.Drawing.Point(247, 42);
            this.label2.Name = "label2";
            this.label2.Size = new System.Drawing.Size(59, 12);
            this.label2.TabIndex = 46;
            this.label2.Text = "End Time:";
            // 
            // dateTimePickerTimeStart
            // 
            this.dateTimePickerTimeStart.CustomFormat = "";
            this.dateTimePickerTimeStart.Format = System.Windows.Forms.DateTimePickerFormat.Time;
            this.dateTimePickerTimeStart.Location = new System.Drawing.Point(159, 38);
            this.dateTimePickerTimeStart.Name = "dateTimePickerTimeStart";
            this.dateTimePickerTimeStart.ShowUpDown = true;
            this.dateTimePickerTimeStart.Size = new System.Drawing.Size(75, 21);
            this.dateTimePickerTimeStart.TabIndex = 48;
            // 
            // label3
            // 
            this.label3.AutoSize = true;
            this.label3.Font = new System.Drawing.Font("宋体", 9F, System.Drawing.FontStyle.Regular, System.Drawing.GraphicsUnit.Point, ((byte)(134)));
            this.label3.Location = new System.Drawing.Point(7, 41);
            this.label3.Name = "label3";
            this.label3.Size = new System.Drawing.Size(71, 12);
            this.label3.TabIndex = 49;
            this.label3.Text = "Start Time:";
            // 
            // dateTimePickerDateStart
            // 
            this.dateTimePickerDateStart.CustomFormat = "yyyy-MM-dd";
            this.dateTimePickerDateStart.Format = System.Windows.Forms.DateTimePickerFormat.Custom;
            this.dateTimePickerDateStart.Location = new System.Drawing.Point(78, 38);
            this.dateTimePickerDateStart.Name = "dateTimePickerDateStart";
            this.dateTimePickerDateStart.Size = new System.Drawing.Size(80, 21);
            this.dateTimePickerDateStart.TabIndex = 47;
            // 
            // textBoxChannelNo
            // 
            this.textBoxChannelNo.Location = new System.Drawing.Point(304, 6);
            this.textBoxChannelNo.Name = "textBoxChannelNo";
            this.textBoxChannelNo.Size = new System.Drawing.Size(156, 21);
            this.textBoxChannelNo.TabIndex = 48;
            // 
            // channelNO_label
            // 
            this.channelNO_label.AutoSize = true;
            this.channelNO_label.Font = new System.Drawing.Font("宋体", 9F, System.Drawing.FontStyle.Regular, System.Drawing.GraphicsUnit.Point, ((byte)(134)));
            this.channelNO_label.Location = new System.Drawing.Point(247, 12);
            this.channelNO_label.Name = "channelNO_label";
            this.channelNO_label.Size = new System.Drawing.Size(65, 12);
            this.channelNO_label.TabIndex = 47;
            this.channelNO_label.Text = "ChannelNo:";
            // 
            // deviceSerialBox
            // 
            this.deviceSerialBox.Location = new System.Drawing.Point(92, 6);
            this.deviceSerialBox.Name = "deviceSerialBox";
            this.deviceSerialBox.Size = new System.Drawing.Size(142, 21);
            this.deviceSerialBox.TabIndex = 54;
            this.deviceSerialBox.TextChanged += new System.EventHandler(this.deviceSerialBox_TextChanged);
            // 
            // label4
            // 
            this.label4.AutoSize = true;
            this.label4.Location = new System.Drawing.Point(3, 9);
            this.label4.Name = "label4";
            this.label4.Size = new System.Drawing.Size(83, 12);
            this.label4.TabIndex = 55;
            this.label4.Text = "Device Serial";
            // 
            // SearchVideo
            // 
            this.AutoScaleDimensions = new System.Drawing.SizeF(6F, 12F);
            this.AutoScaleMode = System.Windows.Forms.AutoScaleMode.Font;
            this.Controls.Add(this.label4);
            this.Controls.Add(this.deviceSerialBox);
            this.Controls.Add(this.dateTimePickerTimeStart);
            this.Controls.Add(this.label3);
            this.Controls.Add(this.dateTimePickerEndTime);
            this.Controls.Add(this.dateTimePickerDateStart);
            this.Controls.Add(this.dateTimePickerEndDate);
            this.Controls.Add(this.search_button);
            this.Controls.Add(this.label2);
            this.Controls.Add(this.textBoxChannelNo);
            this.Controls.Add(this.channelNO_label);
            this.Controls.Add(this.groupBox1);
            this.Name = "SearchVideo";
            this.Size = new System.Drawing.Size(538, 273);
            this.Load += new System.EventHandler(this.Search_Load);
            this.groupBox1.ResumeLayout(false);
            this.groupBox1.PerformLayout();
            this.ResumeLayout(false);
            this.PerformLayout();

        }

        #endregion
        private System.Windows.Forms.GroupBox groupBox1;
        private System.Windows.Forms.Button search_button;
        private System.Windows.Forms.ListView listSecSearchResult;
        private System.Windows.Forms.ColumnHeader no;
        private System.Windows.Forms.ColumnHeader crypt;
        private System.Windows.Forms.ColumnHeader start_time;
        private System.Windows.Forms.ColumnHeader end_time;
        private System.Windows.Forms.DateTimePicker dateTimePickerEndTime;
        private System.Windows.Forms.DateTimePicker dateTimePickerEndDate;
        private System.Windows.Forms.Label label2;
        private System.Windows.Forms.DateTimePicker dateTimePickerTimeStart;
        private System.Windows.Forms.Label label3;
        private System.Windows.Forms.DateTimePicker dateTimePickerDateStart;
        private System.Windows.Forms.TextBox textBoxChannelNo;
        private System.Windows.Forms.Label channelNO_label;
        private System.Windows.Forms.CheckBox checkBox1;
        private System.Windows.Forms.TextBox deviceSerialBox;
        private System.Windows.Forms.Label label4;
    }
}
