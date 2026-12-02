import sqlite3, math
import pandas as pd
import plotly.express as px
import plotly.offline as opy
from flask import render_template, request

class SalesExt:
    def sales_get_data(self):
        conn = sqlite3.connect(self.DB_SALE)

        # 1. TÍNH TỔNG DOANH THU & SẢN PHẨM
        # Dùng pandas (pd) để chạy lệnh SQL và biến kết quả thành một cái bảng dữ liệu (DataFrame) giống như Excel
        summary_df = pd.read_sql_query(
            "SELECT SUM(units_sold) as total_units, SUM(revenue) as total_rev FROM sales_transactions", conn)
        units_sold = summary_df['total_units'][0]  # Lấy ô dữ liệu đầu tiên
        total_revenue = summary_df['total_rev'][0]

        # 2. TÌM SẢN PHẨM BÁN CHẠY NHẤT
        top_prod_df = pd.read_sql_query(
            "SELECT p.product_name FROM sales_transactions s JOIN products p ON s.product_id = p.id GROUP BY p.product_name ORDER BY SUM(s.units_sold) DESC LIMIT 1",
            conn)
        top_product = top_prod_df['product_name'][0]

        # 3. TÍNH PHẦN TRĂM HOÀN THÀNH KPI (Năm 2026)
        target_df = pd.read_sql_query("SELECT target_revenue FROM sales_targets WHERE year = '2026'", conn)
        target = target_df['target_revenue'][0]
        kpi_percent = round((total_revenue / target) * 100) if target > 0 else 0

        # 4. PHÂN LOẠI KHÁCH HÀNG (VIP, Quay lại, Mới)
        # Gom nhóm theo ID khách hàng để xem mỗi người mua bao nhiêu đơn
        cust_df = pd.read_sql_query(
            "SELECT customer_id, COUNT(id) as total_orders FROM sales_transactions GROUP BY customer_id", conn)
        total_cust = len(cust_df)
        vips = len(cust_df[cust_df['total_orders'] >= 5])  # Mua >= 5 lần là VIP
        returnings = len(cust_df[(cust_df['total_orders'] >= 2) & (cust_df['total_orders'] <= 4)])  # Mua 2-4 lần
        news = len(cust_df[cust_df['total_orders'] <= 1])  # Mới mua 1 lần

        # Tính ra phần trăm (%) cho từng tệp khách hàng
        vip_per = round((vips / total_cust) * 100) if total_cust > 0 else 0
        ret_per = round((returnings / total_cust) * 100) if total_cust > 0 else 0
        new_per = round((news / total_cust) * 100) if total_cust > 0 else 0

        # Gọi hàm vẽ biểu đồ đường (trend_chart) ở bên dưới
        trend_html = self.sales_trend_chart(conn)
        conn.close()

        # Đóng gói tất cả vào một cuốn từ điển (Dictionary) để gửi ra giao diện
        return {"units": f"{units_sold:,}", "revenue": f"{total_revenue:,.0f} đ", "top_prod": top_product,
                "kpi": f"{kpi_percent}%", "customer_stats": {"vip": vip_per, "returning": ret_per, "new": new_per},
                "trend_chart": trend_html}

    def sales_trend_chart(self, conn):
        # Lấy tổng số sản phẩm bán ra theo từng tháng
        df = pd.read_sql_query(
            "SELECT strftime('%m', sale_date) as month_num, SUM(units_sold) as total FROM sales_transactions GROUP BY month_num ORDER BY month_num ASC",
            conn)
        if df.empty: return "No data available"

        # Vẽ biểu đồ đường (line chart) với trục X là tháng, Y là tổng sản phẩm
        fig = px.line(df, x='month_num', y='total', markers=True, labels={'month_num': 'Tháng', 'total': 'Sản phẩm'},
                      template="plotly_white")

        # Trang trí biểu đồ: tô màu xanh, tô bóng phía dưới đường line (fill='tozeroy'), nét cong mềm (spline)
        fig.update_traces(line_color='#3b82f6', fill='tozeroy', line_shape="spline")

        # opy.plot biến cái biểu đồ thành một chuỗi HTML (<div>...</div>) để dán vào file HTML
        return opy.plot(fig, auto_open=False, output_type='div')

    def sales_top5(self, conn, search_query=""):
        # 1. TRUY VẤN DỮ LIỆU TỪ 2 BẢNG (JOIN)
        # Lấy tên sản phẩm và tổng số lượng đã bán.
        # Vì dữ liệu nằm ở 2 bảng (sales_transactions lưu số lượng, products lưu tên),
        # nên phải dùng 'JOIN' để ghép chúng lại thông qua cái ID.
        # GROUP BY: Gom nhóm theo tên sản phẩm để tính tổng.
        # ORDER BY ... DESC LIMIT 5: Sắp xếp giảm dần (thằng nào bán nhiều nhất lên đầu) và chỉ bốc đúng 5 thằng.
        df = pd.read_sql_query(
            "SELECT p.product_name, SUM(s.units_sold) as total_units FROM sales_transactions s JOIN products p ON s.product_id = p.id GROUP BY p.product_name ORDER BY total_units DESC LIMIT 5",
            conn)

        # 2. BỘ LỌC TÌM KIẾM (Search)
        # Nếu người dùng có gõ gì đó vào ô tìm kiếm (search_query không rỗng)
        # Dùng Pandas lọc lại bảng: tìm trong cột 'product_name' xem có chứa chuỗi đó không (str.contains).
        # case=False nghĩa là chữ hoa chữ thường gì cũng lụm hết.
        if search_query:
            df = df[df['product_name'].str.contains(search_query, case=False, na=False)]

        # 3. XỬ LÝ KHI KHÔNG CÓ DỮ LIỆU
        # Lỡ tìm từ khóa "áo khoác rách tơi tả" mà không có ai mua thì bảng sẽ trống trơn (empty).
        # Lúc này không vẽ vời gì cả, quăng ra một dòng chữ HTML thông báo luôn.
        if df.empty:
            return "<div style='padding:20px;text-align:center;'>Không có dữ liệu khớp</div>"

        # 4. BẮT ĐẦU VẼ BIỂU ĐỒ CỘT (Bar Chart)
        # Dùng thư viện Plotly Express (px). Trục x là tên sản phẩm, y là số lượng bán.
        # text='total_units': Gắn cái con số tổng lên cột.
        # color_continuous_scale='PuRd': Chơi hệ màu gradient (PuRd = Purple-Red). Cột nào cao (bán nhiều) thì màu đỏ đậm, thấp thì màu tím nhạt.
        fig = px.bar(df, x='product_name', y='total_units', text='total_units',
                     labels={'product_name': 'Product Name', 'total_units': 'Units'}, color='total_units',
                     color_continuous_scale='PuRd')

        # 5. TRANG TRÍ CỘT
        # textposition='outside': Đẩy con số hiển thị lên trên đỉnh của cái cột (thay vì nằm chìm bên trong cột).
        # marker_line_color và width: Vẽ thêm cái viền màu xanh đậm bo xung quanh từng cột cho nó sắc nét.
        # opacity=0.8: Cho màu cột hơi trong suốt một tí (80%) nhìn cho "tây".
        fig.update_traces(textposition='outside', marker_line_color='rgb(8,48,107)', marker_line_width=1.5, opacity=0.8)

        # 6. TĂNG CHIỀU CAO TRỤC Y
        # Cực kỳ tinh tế: Kéo dài trục Y thêm 15% (max * 1.15).
        # Mục đích là để cái con số nằm trên đỉnh cột (ở bước 5) không bị cắt lẹm mất vào cái trần của biểu đồ.
        fig.update_yaxes(range=[0, df['total_units'].max() * 1.15])

        # 7. DỌN DẸP BỐ CỤC (Layout)
        # margin: Chỉnh lề ép sát lại cho đỡ tốn diện tích.
        # bg_color = 'rgba(0,0,0,0)': Chỉnh màu nền của biểu đồ thành trong suốt, để nó tệp với màu nền của trang web.
        # Xóa tiêu đề trục X (xaxis_title="") cho đỡ rườm rà.
        fig.update_layout(margin=dict(t=40, b=0, l=0, r=0), plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)',
                          xaxis_title="", yaxis_title="Units Sold", showlegend=False, transition={'duration': 1000})

        # 8. XUẤT THÀNH HTML
        # Đóng gói nguyên cái biểu đồ vừa vẽ thành một khối thẻ <div> chứa mã HTML/JS để Flask đẩy thẳng qua file html hiển thị lên web.
        return opy.plot(fig, auto_open=False, output_type='div')

    def sales_slow_moving(self, conn, search_query=""):
        # 1. LẤY TẤT CẢ SẢN PHẨM & SẮP XẾP TỪ Ế NHẤT LÊN TRÊN
        # Kéo tên sản phẩm và tổng số lượng đã bán từ 2 bảng transactions và products.
        # ORDER BY total_units ASC: Cực kỳ quan trọng, nó xếp những món bán được ít nhất lên đầu bảng.
        df_all = pd.read_sql_query(
            "SELECT p.product_name, SUM(s.units_sold) as total_units FROM sales_transactions s JOIN products p ON s.product_id = p.id GROUP BY p.product_name ORDER BY total_units ASC",
            conn)

        # 2. XÁC ĐỊNH NHÓM "ĐỘI SỔ" (BOTTOM 30%)
        # Tính ra con số đại diện cho 30% tổng số mặt hàng.
        # math.ceil: Làm tròn lên (ví dụ 3.1 món thì tính là 4 món).
        # max(1, ...): Đảm bảo ít nhất cũng phải có 1 món bị lôi ra kiểm điểm, không được bằng 0.
        num_bottom = max(1, math.ceil(len(df_all) * 0.3))

        # Cắt lấy đúng số lượng 'num_bottom' sản phẩm từ trên xuống (do bước 1 đã xếp ế nhất lên đầu).
        # .copy() để tạo ra một bản sao độc lập, tránh bị cảnh báo lỗi của Pandas khi sửa dữ liệu sau này.
        df_bottom = df_all.head(num_bottom).copy()

        # 3. LẤY DỮ LIỆU ĐỂ SO SÁNH ĐÀ TĂNG TRƯỞNG (THÁNG 11 vs THÁNG 12)
        # Lấy thêm số liệu của riêng tháng 11 và 12 để xem mấy món ế này dạo gần đây có tiến triển gì không.
        df_monthly = pd.read_sql_query(
            "SELECT p.product_name, strftime('%m', s.sale_date) as month, SUM(s.units_sold) as units FROM sales_transactions s JOIN products p ON s.product_id = p.id WHERE month IN ('11','12') GROUP BY p.product_name, month",
            conn)

        # Kiểm tra xem có dữ liệu của tháng 11, 12 không
        if not df_monthly.empty:
            # 4. XOAY BẢNG DỮ LIỆU (PIVOT)
            # Biến cột 'month' thành các cột riêng biệt (cột '11' và cột '12').
            # Cột 'units' sẽ là giá trị điền vào lưới.
            # .fillna(0): Chỗ nào (tháng nào) không bán được cái nào thì điền số 0 vào thay vì để trống (NaN).
            df_pivot = df_monthly.pivot(index='product_name', columns='month', values='units').fillna(0)

            # Đề phòng trường hợp database mất sạch dữ liệu của nguyên 1 tháng, ta tự tạo cột tháng đó và gán bằng 0.
            if '11' not in df_pivot: df_pivot['11'] = 0
            if '12' not in df_pivot: df_pivot['12'] = 0

            # 5. TÍNH TỶ LỆ TĂNG TRƯỞNG (GROWTH RATE)
            # Công thức: (Tháng sau - Tháng trước) / Tháng trước.
            # .replace(0, 1) ở mẫu số là một mẹo nhỏ: Nếu tháng 11 bán được 0 cái, thì thay bằng 1 để máy tính không bị báo lỗi "Chia cho số 0" (Division by zero).
            df_pivot['growth'] = (df_pivot['12'] - df_pivot['11']) / df_pivot['11'].replace(0, 1)

            # 6. GHÉP BẢNG TĂNG TRƯỞNG VÀO BẢNG ĐỘI SỔ
            # Gắn cột 'growth' vừa tính vào cái danh sách 30% sản phẩm ế lúc nãy (df_bottom).
            # how='left': Giữ nguyên danh sách ế, ai có data tăng trưởng thì đắp vào, ai không có thì thành NaN.
            # .fillna(0): Chuyển các ô NaN (không có thông tin tăng trưởng) thành 0%.
            df_final = df_bottom.merge(df_pivot[['growth']], on='product_name', how='left').fillna(0)
        else:
            # Nếu database hoàn toàn không có dữ liệu tháng 11 và 12, thì đành chịu.
            # Vẫn xuất ra danh sách ế, và cho tốc độ tăng trưởng của tất cả bằng 0.
            df_final = df_bottom
            df_final['growth'] = 0

        # 7. PHÂN LOẠI TRẠNG THÁI (STATUS) DỰA TRÊN TĂNG TRƯỞNG
        def classify(g):
            p = g * 100  # Đổi ra phần trăm (ví dụ 0.15 thành 15%)
            if p < -10:
                return 'low'  # Giảm mạnh (âm hơn 10%) -> Tệ (low)
            elif p <= 10:
                return 'stable'  # Loanh quanh trong khoảng -10% đến +10% -> Đứng im (stable)
            return 'improving'  # Tăng hơn 10% -> Đang có dấu hiệu tốt lên (improving)

        # Áp dụng cái hàm phân loại ở trên cho từng dòng trong cột 'growth' để tạo ra cột mới tên là 'status'
        df_final['status'] = df_final['growth'].apply(classify)

        # 8. ÁP DỤNG BỘ LỌC TÌM KIẾM TỪ KHÓA
        # Nếu user có gõ từ khóa tìm kiếm (search_query), thì lọc lại bảng một lần nữa.
        # str.contains(..., case=False): Tìm chuỗi không phân biệt hoa/thường.
        if search_query:
            df_final = df_final[df_final['product_name'].str.contains(search_query, case=False, na=False)]

        # 9. ĐÓNG GÓI XUẤT XƯỞNG
        # Chuyển cái bảng Pandas DataFrame thành một list các từ điển (dictionary) để Flask dễ dàng đẩy qua file HTML (bằng vòng lặp for).
        # Ví dụ kết quả: [{'product_name': 'Áo', 'total_units': 5, 'growth': 0.2, 'status': 'improving'}, {...}]
        return df_final.to_dict(orient='records')

    def sales_index(self):
        # Lấy từ khóa tìm kiếm (nếu có) từ thanh URL (ví dụ: ?q=áo thun)
        search_query = request.args.get('q', '').strip()
        conn = sqlite3.connect(self.DB_SALE)
        try:
            # Gom nhặt tất cả dữ liệu từ các hàm ở trên lại
            top5 = self.sales_top5(conn, search_query)
            data = self.sales_get_data()
            data['slow_prods'] = self.sales_slow_moving(conn, search_query)

            # Render file 'sales.html' và truyền toàn bộ dữ liệu (data, top5) qua đó để hiển thị lên màn hình
            return render_template('sales.html', d=data, top5=top5, search_query=search_query)
        except Exception as e:
            return f"Lỗi hệ thống: {e}"
        finally:
            conn.close()