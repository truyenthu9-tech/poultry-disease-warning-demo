const express = require('express');
const cors = require('cors');
require('dotenv').config();

const app = express();
const PORT = process.env.PORT || 5000;

app.use(cors());
app.use(express.json());

// Route kiểm tra server
app.get('/', (req, res) => {
  res.send('Backend is running');
});

// Route đăng ký (ví dụ cơ bản)
app.post('/api/register', (req, res) => {
  const { username, email, password } = req.body;
  if (!username || !email || !password) {
    return res.status(400).json({ message: 'Vui lòng điền đầy đủ thông tin' });
  }
  res.json({ message: 'Đăng ký thành công', user: { username, email } });
});

app.listen(PORT, () => {
  console.log(`Server running on port ${PORT}`);
});
