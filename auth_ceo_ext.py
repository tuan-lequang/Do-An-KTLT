import sqlite3, os
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.offline as opy
from flask import render_template, request, redirect, url_for, session, jsonify
from sklearn.linear_model import LinearRegression
from sklearn.metrics import r2_score

class AuthCeoExt:
    # --- TIỆN ÍCH CHUNG ---
    def get_db(self, path):
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        return conn

    def save_to_downloads(self, filename, content):
        downloads = os.path.join(os.path.expanduser("~"), "Downloads")
        os.makedirs(downloads, exist_ok=True)
        filepath = os.path.join(downloads, filename)
        with open(filepath, "w", encoding="utf-8-sig", newline="") as f:
            f.write(content)
        return filepath

    def inject_global_variables(self): # gán biến vào các file giao diện html, để máy biết ai là admin ai là user để hiện giao diện sidemenu, settings chỉ hiện bên ceo
        is_admin = False
        if 'user_email' in session:
            user = self.get_account_from_db(session['user_email'])
            if user and user.get('role') == 'admin':
                is_admin = True
        return dict(is_admin=is_admin)

    # --- AUTH & USERS ---
    def index(self):
        return redirect(url_for("login"))

    def get_account_from_db(self, email):
        conn = self.get_db(self.DB_USER)
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM accounts WHERE email = ?", (email,))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None

    def get_full_user_info(self, email):
        conn = self.get_db(self.DB_USER)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT a.email, a.password, a.role, a.department_name AS department, d.manager_name AS manager, d.phone
            FROM accounts a LEFT JOIN departments d ON a.email = d.email WHERE a.email = ?
        """, (email,))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None

    # [CHANGED] Thêm 2 param mới: role và created_by (cũ: chỉ có email, password)
    def add_user_to_db(self, email, password, role='department', created_by=''):
        conn = self.get_db(self.DB_USER)
        cursor = conn.cursor()
        try:
            # Chèn dữ liệu vào bảng accounts. Cột department_name tạm thời để rỗng ('').
            cursor.execute(
                "INSERT INTO accounts (department_name, email, password, role, created_by) VALUES ('', ?, ?, ?, ?)",
                (email, password, role, created_by)
            )
            conn.commit()  # Lưu thay đổi vào database
            success = True
        except sqlite3.IntegrityError:
            # Bắt lỗi nếu email đã tồn tại (do cột email trong DB thường được set là UNIQUE)
            success = False
        finally:
            conn.close()
        return success  # Trả về True/False cho hàm signup biết

    def update_user_info_db(self, email, department, manager, phone):
        # 1. Mở kết nối tới database User và tạo con trỏ (cursor) để thao tác
        conn = self.get_db(self.DB_USER)
        cursor = conn.cursor()

        try:
            # 2. CẬP NHẬT BẢNG 'accounts'
            # Tìm dòng có email tương ứng và sửa lại cột department_name
            cursor.execute("UPDATE accounts SET department_name = ? WHERE email = ?", (department, email))

            # 3. CHUẨN BỊ DỮ LIỆU ĐỂ LƯU VÀO BẢNG 'departments'
            # Do bảng departments trong thiết kế của bạn có lưu cả mật khẩu,
            # nên hệ thống phải vòng lại bảng accounts để "móc" cái mật khẩu ra trước.
            cursor.execute("SELECT password FROM accounts WHERE email = ?", (email,))
            pwd_row = cursor.fetchone()
            password = pwd_row[0] if pwd_row else ''  # Nếu tìm thấy thì lấy mật khẩu, không thì để trống

            # 4. KIỂM TRA BẢNG 'departments'
            # Xem thử user này đã từng có hồ sơ bên bảng phòng ban chưa
            cursor.execute("SELECT email FROM departments WHERE email = ?", (email,))

            if cursor.fetchone():
                # TÌNH HUỐNG A: ĐÃ CÓ HỒ SƠ
                # -> Dùng lệnh UPDATE để ghi đè thông tin mới (phòng ban, tên quản lý, sđt)
                cursor.execute(
                    "UPDATE departments SET department_name = ?, manager_name = ?, phone = ? WHERE email = ?",
                    (department, manager, phone, email))
            else:
                # TÌNH HUỐNG B: CHƯA CÓ HỒ SƠ (User mới lần đầu cập nhật thông tin)
                # -> Dùng lệnh INSERT INTO để tạo hẳn một dòng mới tinh, chèn luôn cả cái mật khẩu vừa lấy ở bước 3 vào.
                cursor.execute(
                    "INSERT INTO departments (department_name, manager_name, phone, email, password) VALUES (?, ?, ?, ?, ?)",
                    (department, manager, phone, email, password))

            # 5. LƯU THAY ĐỔI
            # Phải có dòng này thì nãy giờ chỉnh sửa nó mới thực sự được ghi vào file SQLite
            conn.commit()

        except Exception as e:
            # Bắt lỗi: Nếu database bị khóa, sai cú pháp SQL... thì in ra để lập trình viên biết đường sửa
            print("Lỗi update database:", e)

        finally:
            # 6. ĐÓNG KẾT NỐI
            # Dù thành công hay bị lỗi thì cuối cùng cũng phải đóng database lại để giải phóng bộ nhớ
            conn.close()

    def login(self):
        error = None
        if request.method == 'POST':  # Nếu người dùng bấm "Log In"
            # Lấy dữ liệu từ form
            email = request.form.get('email')
            password = request.form.get('password')
            form_role = request.form.get('role')  # Lấy vai trò mà user chọn trên giao diện (ví dụ: radio button)

            user = self.get_account_from_db(email)  # Tìm user trong DB

            if user:  # Nếu tìm thấy email trong hệ thống
                if user['password'] == password:  # So sánh mật khẩu nhập vào với mật khẩu trong DB
                    db_role = user.get('role')  # Lấy vai trò thực sự của user từ DB

                    # Kiểm tra xem user chọn vai trò trên giao diện có khớp với quyền trong DB không
                    if form_role == 'user' and db_role != 'department':
                        error = "This account does not have user privileges."
                    elif form_role == 'admin' and db_role != 'admin':
                        error = "This account does not have admin privileges."
                    else:
                        # Đăng nhập thành công! Lưu email vào session (biến phiên)
                        # Đây là cách Flask ghi nhớ bạn đã đăng nhập ở các trang tiếp theo
                        session['user_email'] = user['email']
                        return redirect(url_for('user_info'))  # Chuyển hướng tới trạm trung chuyển user_info
                else:
                    error = "Email or password is incorrect."  # Sai pass
            else:
                error = "Email has not been registered."  # Không có email trong hệ thống

        # Render giao diện kèm lỗi (nếu có)
        return render_template('log_in.html', error=error)

    def signup(self):
        error = None  # Khởi tạo biến lưu thông báo lỗi (mặc định là không có)
        if request.method == 'POST':  # Kiểm tra xem người dùng có đang bấm nút "Submit" trên form không
            # Lấy dữ liệu người dùng nhập từ các ô input trong file HTML (dựa vào thuộc tính name="")
            email = request.form.get('email')
            password = request.form.get('password')
            confirm_password = request.form.get('confirm_password')

            # Bắt đầu kiểm tra tính hợp lệ (Validation)
            if not email or not password:
                error = "Please enter all the required information."  # Báo lỗi nếu để trống
            elif password != confirm_password:
                error = "Password doesn't match"  # Báo lỗi nếu gõ lại mật khẩu bị sai
            else:
                # Nếu mọi thứ hợp lệ, gọi hàm add_user_to_db để lưu vào database SQLite
                # Lưu ý: role được set cứng là 'admin' và created_by chính là email của người đó
                if self.add_user_to_db(email, password, role='admin', created_by=email):
                    return redirect(url_for('login'))  # Thêm thành công -> Chuyển hướng sang trang đăng nhập
                else:
                    error = "This email is already registered"  # Thêm thất bại (do hàm add_user_to_db trả về False, thường là do trùng email)

        # Nếu không phải POST (tức là người dùng mới vào trang) hoặc có lỗi, render lại trang đăng ký kèm câu thông báo lỗi
        return render_template('sign_up.html', error=error)

    def user_info(self):
        # Bảo mật cơ bản: Nếu không có thẻ 'user_email' trong session -> Đuổi về trang login
        if 'user_email' not in session: return redirect(url_for('login'))
        current_email = session['user_email']

        # Đoạn này xử lý khi user bấm nút "Cập nhật thông tin" ngay tại trang user_info
        if request.method == 'POST':
            # Cập nhật thông tin phòng ban, quản lý, số điện thoại vào database
            self.update_user_info_db(current_email, request.form.get('department'), request.form.get('manager'),
                                     request.form.get('phone'))

            # Lấy lại thông tin mới nhất sau khi cập nhật
            user = self.get_account_from_db(current_email)
            dept = user.get('department_name', '') if user else ''
            role = user.get('role', '') if user else ''

            # LOGIC ĐIỀU HƯỚNG TÀI KHOẢN ADMIN:
            if role == 'admin':
                # Nếu admin này tự tạo tài khoản (created_by trùng với email) -> Đưa về trang settings để setup
                if user and user.get('created_by') == current_email:
                    return redirect('/settings')
                # Nếu là admin nhưng do người khác tạo -> Đưa về dashboard chung
                return redirect('/dashboard')

            # LOGIC ĐIỀU HƯỚNG TÀI KHOẢN NHÂN VIÊN:
            # Map (ánh xạ) tên phòng ban với đường dẫn tương ứng
            DEPT_ROUTES = {
                'marketing_department': '/mkt/dashboard',
                'inventory_department': '/inv/dashboard',
                'sales_department': '/sales',
                'accounting_n_finance_department': '/acc/dashboard'
            }
            target = DEPT_ROUTES.get(dept)  # Tìm đường dẫn dựa vào tên phòng ban
            if target: return redirect(target)  # Đưa nhân viên về đúng phòng

        # Phần này chạy khi user mới đăng nhập thành công và được redirect tới đây (chưa bấm POST cập nhật)
        user_data = self.get_full_user_info(current_email)
        if not user_data: return redirect(url_for('logout'))  # Lỗi không thấy data thì bắt đăng xuất

        # Hiển thị trang user_info (thường chứa form để họ điền department, phone, manager)
        return render_template('user_info.html', user=user_data)

    def logout(self):
        session.pop('user_email', None)
        return redirect(url_for('login'))

    def signout(self):
        session.pop('user_email', None)
        return redirect(url_for('login'))

    # --- CEO DASHBOARD ---
    def ceo_get_pie(self, table, keyword, value_col, h=170):
        conn = self.get_db(self.DB_ACC)
        df = pd.read_sql_query(f"SELECT Department, {value_col} FROM {table} WHERE Items != '{keyword}'", conn)
        conn.close()
        if df.empty: return ""
        df[value_col] = df[value_col].astype(str).str.replace(',', '').astype(float)
        df_g = df.groupby('Department', as_index=False)[value_col].sum()
        df_g['Value_M'] = df_g[value_col] / 1_000_000
        colors = ['#5D5FEF', '#FF947A', '#3CD856', '#FACC15', '#2DD4BF', '#A78BFA', '#38BDF8']
        fig = px.pie(df_g, names='Department', values='Value_M', hole=0, color_discrete_sequence=colors)
        fig.update_traces(textinfo='none', marker=dict(line=dict(color='#FFFFFF', width=2)), hovertemplate='<b>%{label}</b><br>%{value:,.1f}M<br>%{percent}<extra></extra>')
        fig.update_layout(margin=dict(l=5, r=5, t=5, b=5), height=h, paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)', showlegend=False)
        return opy.plot(fig, auto_open=False, output_type='div', config={'responsive': True, 'displayModeBar': False})

    def ceo_get_kpi(self):
        conn = self.get_db(self.DB_ACC)
        rows = conn.execute("SELECT * FROM TodaysSales").fetchall()
        conn.close()
        # FIX: Dùng .strip() để xóa khoảng trắng thừa ở hai đầu tên Metric
        return {str(row['Metric']).strip(): {'val': row['Value'], 'status': row['Status']} for row in rows}

    def ceo_dashboard(self):
        if 'user_email' not in session: return redirect(url_for('login'))

        # 1. Lấy KPI gốc từ bảng TodaysSales
        kpi = self.ceo_get_kpi()

        # 2. TRUY VẤN TỔNG THỰC TẾ (Dùng SQL SUM để tuyệt đối chính xác)
        conn = self.get_db(self.DB_ACC)
        try:
            # Lệnh này sẽ tự dọn dẹp dấu phẩy và ép kiểu để tính tổng
            res = conn.execute("""
                SELECT SUM(CAST(REPLACE(REPLACE(Amount_VND, ',', ''), 'VND', '') AS FLOAT)) 
                FROM DetailedExpenses 
                WHERE Items NOT LIKE '%TOTAL%'
            """).fetchone()
            actual_total_cost = res[0] if res[0] else 0
        except Exception as e:
            print(f"--- [LỖI SQL] ---: {e}")
            actual_total_cost = 0
        finally:
            conn.close()

        display_number = f"{actual_total_cost / 1_000_000:,.0f}M"

        # In ra màn hình đen (Terminal) để kiểm tra
        print(f"--- [DEBUG] CEO DASHBOARD LOADED - ACTUAL COST: {display_number} ---")

        # 3. ÉP GHI ĐÈ VÀO DICTIONARY (Bất kể database có gì)
        # Tui tạo sẵn 1 key chuẩn để HTML chắc chắn đọc được
        kpi['Total Cost'] = {'val': display_number, 'status': 'Updated'}

        pie_rev = self.ceo_get_pie('RevenueDetails', 'TOTAL', 'Amount_VND')
        pie_cost = self.ceo_get_pie('DetailedExpenses', 'TOTAL', 'Amount_VND')

        return render_template("ceo_dashboard.html", kpi=kpi,
                               pie_rev=pie_rev, pie_cost=pie_cost,
                               is_admin=session.get('is_admin'))

    def ceo_reports(self):
        return render_template("ceo_reports.html")

    # [CHANGED] Mới: get_accounts(self, owner_email) — lọc WHERE created_by = owner_email
    def get_accounts(self, owner_email):
        conn = self.get_db(self.DB_USER)
        rows = conn.execute(
            """SELECT a.id, d.manager_name AS manager, a.department_name AS department,
                      a.email, a.password, d.phone, a.role
               FROM accounts a LEFT JOIN departments d ON a.email = d.email
               WHERE a.created_by = ?""",   # [CHANGED] thêm điều kiện lọc theo owner
            (owner_email,)
        ).fetchall()
        conn.close()
        return rows

    def ceo_settings(self):
        if 'user_email' not in session: return redirect(url_for('login'))
        current_email = session['user_email']
        user = self.get_account_from_db(current_email)

        # Xác định xem đây có phải là CEO mới tự đăng ký không
        is_new_ceo = bool(user and user.get('created_by') == current_email)

        # Lấy danh sách tài khoản thuộc về CEO này
        accounts = self.get_accounts(current_email)

        # Gom tất cả tên phòng ban thành 1 chuỗi chữ thường để tìm từ khóa
        all_depts_str = " ".join([str(acc['department']).lower().strip() for acc in accounts if acc['department']])

        return render_template("ceo_settings.html",
                               accounts=accounts,
                               is_new_ceo=is_new_ceo,
                               all_depts_str=all_depts_str)
    # [CHANGED] Cũ: INSERT không có created_by → accounts tạo ra không biết thuộc CEO nào
    def api_create_account(self):
        data = request.get_json()
        owner = session.get('user_email', '')  # Lấy email của CEO đang đăng nhập

        # Lấy đầy đủ thông tin từ giao diện
        email = data.get("email")
        password = data.get("password")
        department = data.get("department", "")
        manager = data.get("manager", "")
        phone = data.get("phone", "")

        conn = self.get_db(self.DB_USER)
        try:
            # 1. Lưu email, mật khẩu và department_name vào bảng accounts
            conn.execute(
                "INSERT INTO accounts (department_name, email, password, role, created_by) VALUES (?, ?, ?, 'department', ?)",
                (department, email, password, owner)
            )
            conn.commit()

            # 2. Gọi hàm đồng bộ thông tin sang bảng departments để lưu manager và phone
            self.update_user_info_db(email, department, manager, phone)

            return jsonify({"message": "Create success"})
        except Exception as e:
            return jsonify({"message": "Error: " + str(e)})
        finally:
            conn.close()
    def api_update_account(self):
        data = request.get_json()
        try:
            self.update_user_info_db(data.get("email"), data.get("department"), data.get("manager"), data.get("phone"))
            return jsonify({"message": "Update success"})
        except Exception as e:
            return jsonify({"message": "Error: " + str(e)})

    def api_delete_account(self):
        data = request.get_json()
        email = data.get("email")
        conn = self.get_db(self.DB_USER)
        try:
            conn.execute("DELETE FROM accounts WHERE email = ?", (email,))
            conn.execute("DELETE FROM departments WHERE email = ?", (email,))
            conn.commit()
            return jsonify({"message": "Delete success"})
        except Exception as e:
            return jsonify({"message": "Error: " + str(e)})
        finally:
            conn.close()

    def api_get_account(self):
        email = request.args.get("email")
        conn = self.get_db(self.DB_USER)
        row = conn.execute("SELECT a.email, a.password, a.department_name AS department, d.manager_name AS manager, d.phone FROM accounts a LEFT JOIN departments d ON a.email = d.email WHERE a.email = ?", (email,)).fetchone()
        conn.close()
        return jsonify(dict(row)) if row else jsonify({})

    def forecast_revenue(self):
        conn = self.get_db(self.DB_ACC)
        df = pd.read_sql_query("SELECT Month, Revenue_VND FROM MonthlyRevenue", conn)
        conn.close()
        if df.empty or len(df) < 2: return jsonify({'forecast': '--', 'month': 'No data', 'r2': '--'})
        df['Month_Num'] = np.arange(1, len(df) + 1)
        X, y = df[['Month_Num']].values, df['Revenue_VND'].values
        model = LinearRegression()
        model.fit(X, y)
        pred_val = model.predict(np.array([[len(df) + 1]]))[0]
        r2 = r2_score(y, model.predict(X))
        last_month_str = df['Month'].iloc[-1]
        months_order = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']
        next_m_str = months_order[(months_order.index(last_month_str) + 1) % 12] if last_month_str in months_order else "Next Month"
        return jsonify({'forecast': f"{pred_val / 1000000:,.1f}M", 'month': next_m_str, 'r2': f"{r2:.2f}"})